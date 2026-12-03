"""Políticas por participante, configuración y trazas RL de la V4.1.

Entrena con simulador local. En vivo, una estrategia orienta al LLM:
no sustituye el voto, no inspecciona pensamientos privados ni llama APIs.
"""
from __future__ import annotations
import json
import logging
import os
import random
import threading
from pathlib import Path

from .rl_agent import QLearner
from .rl_environment import ACTIONS, MOODS, encode_state, stage_for_turn
from .rl_evaluation import evaluate
from .rl_training import train_agent
from . import store

logger = logging.getLogger('casa.rl')
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = ROOT / 'data' / 'ql_policy.json'
PEOPLE = tuple(store.PEOPLE)
GUIDANCE = {
    'cooperar': 'COOPERAR: escuchar, apoyar y buscar un acuerdo, sin perder tu personalidad.',
    'negociar': 'NEGOCIAR: proponer una solución o intercambio concreto ante la situación.',
    'confrontar': 'CONFRONTAR CON RESPETO: cuestionar una idea o conducta sin inventar hechos ni agredir.',
    'observar': 'OBSERVAR: hacer preguntas y reunir información antes de comprometerte.'
}


def validate_params(offer):
    if not isinstance(offer, dict):
        raise ValueError('Los parámetros deben ser un objeto JSON')
    def number(name, lower, upper, default):
        try:
            value = float(offer.get(name, default))
        except (TypeError, ValueError) as ex:
            raise ValueError(f'{name} debe ser numérico') from ex
        if not lower <= value <= upper:
            raise ValueError(f'{name} fuera de rango [{lower}, {upper}]')
        return value
    alpha = number('alpha', .01, 1.0, .30)
    gamma = number('gamma', 0.0, 1.0, .90)
    epsilon = number('epsilon', 0.0, .95, .20)
    try:
        episodes = int(offer.get('episodes', 500))
    except (TypeError, ValueError) as ex:
        raise ValueError('episodes debe ser entero') from ex
    if not 50 <= episodes <= 5000:
        raise ValueError('episodes debe estar entre 50 y 5000')
    return {'alpha': alpha, 'gamma': gamma, 'epsilon': epsilon, 'episodes': episodes}


def perceived_state(actor, previous, completed, total):
    """Estado discreto calculado solo con información PÚBLICA."""
    phase = stage_for_turn(completed, total)
    relationship = 'amigo' if previous and previous.get('actor') == store.PEOPLE[actor]['friend'] else 'otro'
    body = str((previous or {}).get('body', '')).lower()
    hostility = ('desconf', 'acus', 'traici', 'mentir', 'culpa', 'sospech', 'rival', 'no te creo', 'no conf', 'trampos')
    warmth = ('gracias', 'juntos', 'apoy', 'amig', 'confío', 'confio', 'bien hecho', 'te ayudo', 'acuerdo')
    if any(word in body for word in hostility):
        mood = 'hostil'
    elif any(word in body for word in warmth):
        mood = 'amistoso'
    else:
        mood = 'neutral'
    return encode_state(phase, mood, relationship)


class RLService:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get('HOUSE_RL_POLICY', DEFAULT_FILE))
        self.lock = threading.RLock()
        self.enabled = True
        self.parameters = validate_params({})
        self.models = {}
        self.report = {}
        self.pending = {}
        self._load_or_train()

    def _load_or_train(self):
        if self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if data.get('version') != 1:
                    raise ValueError('Versión de política desconocida')
                self.parameters = validate_params(data['parameters'])
                self.enabled = bool(data.get('enabled', True))
                self.models = {
                    actor: QLearner(self.parameters['alpha'], self.parameters['gamma'],
                                    self.parameters['epsilon'], seed=42 + i,
                                    table=data['tables'][actor])
                    for i, actor in enumerate(PEOPLE)
                }
                self.report = data.get('report', {})
                logger.info('RL: política local recuperada de %s', self.path)
                return
            except (OSError, KeyError, ValueError, TypeError) as error:
                logger.warning('RL: no se pudo cargar política (%s), se reentrena', error)
        self.train(self.parameters, save=True)

    def save(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            blob = {
                'version': 1, 'enabled': self.enabled,
                'parameters': dict(self.parameters),
                'tables': {a: m.q for a, m in self.models.items()},
                'report': self.report,
            }
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(blob, ensure_ascii=False, indent=2), encoding='utf-8')
            os.replace(temp, self.path)

    def train(self, params, save=True):
        valid = validate_params(params)
        new_models = {}
        new_reports = {}
        # No depende de ninguna API externa.
        for i, actor in enumerate(PEOPLE):
            model, training = train_agent(**valid, seed=42 + i * 100_003)
            heldout = evaluate(model, episodes=120, seed=700_000 + i * 20_003)
            new_models[actor] = model
            new_reports[actor] = {'training': training, 'evaluation': heldout}
        with self.lock:
            self.parameters = valid
            self.models = new_models
            self.report = new_reports
            self.pending = {}
            if save:
                self.save()
        logger.info('RL: entrenamiento local %s episodios por agente; coste LLM=0', valid['episodes'])
        return self.state()

    def set_enabled(self, value):
        if type(value) is not bool:
            raise ValueError('enabled debe ser true o false')
        with self.lock:
            self.enabled = value
            self.save()
            return self.state()

    def state(self):
        with self.lock:
            outcomes = [r['evaluation'] for r in self.report.values()]
            def mean(key, method):
                return round(sum(x[method][key] for x in outcomes) / len(outcomes), 3) if outcomes else None
            return {
                'enabled': self.enabled,
                'parameters': dict(self.parameters),
                'evaluation': {'learned_avg': mean('avg_reward', 'learned'),
                               'random_avg': mean('avg_reward', 'random'),
                               'learned_positive': mean('positive_percent', 'learned'),
                               'random_positive': mean('positive_percent', 'random'),
                               'evaluation_episodes_per_actor': 120},
                'agents': {a: {'states': len(model.q),
                               'last_training_50': self.report.get(a, {}).get('training', {}).get('train_last_50')}
                           for a, model in self.models.items()},
                'methodology': 'Q-Learning tabular en entorno social SIMULADO, recompensa diseñada; evaluación con semillas aparte. '
                               'La estrategia orienta el prompt del LLM, no entrena Gemini/DeepSeek ni garantiza una victoria.',
                'llm_calls_for_training': 0,
            }

    def prepare(self, actor, previous, completed, total):
        if not self.enabled:
            return None
        with self.lock:
            state = perceived_state(actor, previous, completed, total)
            model = self.models[actor]
            action = model.choose(state, explore=True)
            value = model.values(state)[action]
            return {'state': state, 'action': action, 'q': round(value, 4),
                    'guidance': GUIDANCE[action]}

    def record(self, sid, actor, plan):
        if not plan:
            return
        with self.lock:
            self.pending[actor] = dict(plan)
        store.log_rl(sid, actor, plan['state'], plan['action'], plan['q'], None, 'Estrategia aplicada al diálogo')
        logger.info('RL | %s | estado=%s | estrategia=%s | Q=%.3f', actor, plan['state'], plan['action'], plan['q'])

    def feedback(self, sid, speaker, target, message, total, completed):
        """Refuerzo online SOLO por respuestas públicas dirigidas al agente.

        Una recompensa por regla heurística, no un juicio objetivo. Al no haber
        respuesta directa no inventamos recompensa ni actualizamos la Q.
        """
        if not self.enabled or target not in PEOPLE or speaker == target:
            return
        with self.lock:
            pending = self.pending.pop(target, None)
            if not pending:
                return
            body = str(message).lower()
            friendly = ('gracias', 'apoy', 'acuerdo', 'juntos', 'vale', 'buena idea', 'perfecto')
            hostile = ('desconf', 'mentir', 'traici', 'no te creo', 'trampos', 'culpa')
            reward = .6 if any(s in body for s in friendly) else (-.6 if any(s in body for s in hostile) else .05)
            next_state = perceived_state(target, {'actor': speaker, 'body': message}, completed, total)
            self.models[target].update(pending['state'], pending['action'], reward, next_state)
            store.log_rl(sid, target, pending['state'], pending['action'], pending['q'], reward,
                         f'Reacción pública de {speaker}; recompensa heurística')
            self.save()

    def start_season(self):
        with self.lock:
            self.pending = {}
