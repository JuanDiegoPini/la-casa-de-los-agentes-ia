"""Entorno de convivencia SIMULADO para entrenar Q-Learning sin usar APIs.

Las recompensas son reglas de diseño del experimento, NO una medición
empírica de la conducta humana ni un resultado garantizado en la casa real.
"""
from __future__ import annotations
import random

ACTIONS = ("cooperar", "negociar", "confrontar", "observar")
PHASES = ("bienvenida", "reto", "tension")
MOODS = ("amistoso", "neutral", "hostil")
RELATIONSHIPS = ("amigo", "otro")


def encode_state(phase: str, mood: str, relationship: str) -> str:
    if phase not in PHASES or mood not in MOODS or relationship not in RELATIONSHIPS:
        raise ValueError("Estado RL desconocido")
    return f"{phase}|{mood}|{relationship}"


def stage_for_turn(i: int, length: int) -> str:
    fraction = i / max(1, length)
    return "bienvenida" if fraction < .30 else ("reto" if fraction < .72 else "tension")


class HouseSimulation:
    """MDP discreto: etapas y clima social, sin llamadas pagadas.

    En cada episodio el agente decide una estrategia, recibe una reacción
    estocástica y una recompensa compuesta por convivencia y continuidad.
    """
    def __init__(self, seed: int = 0, horizon: int = 6):
        self.rng = random.Random(seed)
        self.horizon = horizon
        self.steps = 0
        self.mood = "neutral"
        self.relationship = "otro"
        self.positive = 0
        self.health = 0.0

    def reset(self) -> str:
        self.steps = 0
        self.mood = self.rng.choice(MOODS)
        self.relationship = self.rng.choice(RELATIONSHIPS)
        self.positive = 0
        self.health = 0.0
        return encode_state(stage_for_turn(0, self.horizon), self.mood, self.relationship)

    def step(self, action: str):
        if action not in ACTIONS:
            raise ValueError("Acción RL desconocida")
        phase = stage_for_turn(self.steps, self.horizon)
        # Preferencias simuladas, explícitas y discutibles (hipótesis).
        phase_gain = {
            "bienvenida": {"cooperar": .48, "negociar": .20, "confrontar": -.48, "observar": .05},
            "reto": {"cooperar": .22, "negociar": .52, "confrontar": -.22, "observar": -.02},
            "tension": {"cooperar": .16, "negociar": .43, "confrontar": -.07, "observar": .08},
        }[phase][action]
        mood_gain = {
            "amistoso": {"cooperar": .31, "negociar": .08, "confrontar": -.34, "observar": .03},
            "neutral": {"cooperar": .12, "negociar": .19, "confrontar": -.09, "observar": .02},
            "hostil": {"cooperar": .12, "negociar": .35, "confrontar": -.43, "observar": .09},
        }[self.mood][action]
        friend_gain = (.26 if action == "cooperar" else -.44 if action == "confrontar" else .03) if self.relationship == "amigo" else 0.0
        tendency = phase_gain + mood_gain + friend_gain
        probability_good = max(.08, min(.92, .50 + .29 * tendency))
        supportive = self.rng.random() < probability_good
        reward = tendency + (.48 if supportive else -.55)
        self.positive += int(supportive)
        self.health += reward
        self.mood = "amistoso" if supportive else "hostil"
        self.steps += 1
        done = self.steps >= self.horizon
        # Recompensa terminal propia del simulador, no votos reales.
        if done:
            reward += .45 if self.positive >= self.horizon // 2 + 1 else -.45
        if self.rng.random() < .30:
            self.relationship = self.rng.choice(RELATIONSHIPS)
        phase = stage_for_turn(min(self.steps, self.horizon - 1), self.horizon)
        state = encode_state(phase, self.mood, self.relationship)
        return state, round(reward, 5), done
