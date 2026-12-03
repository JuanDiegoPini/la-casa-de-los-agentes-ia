"""Pruebas Q-Learning. No usan Gemini, DeepSeek ni tokens pagados."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from house import store
from house.rl_agent import QLearner
from house.rl_environment import HouseSimulation, encode_state
from house.rl_evaluation import evaluate
from house.rl_service import RLService, perceived_state, validate_params
from house.rl_training import train_agent


class QLearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = store.DB
        store.DB = Path(self.tmp.name) / 'test.sqlite3'
        store.initialize()

    def tearDown(self):
        store.DB = self.old_db
        self.tmp.cleanup()

    def test_bellman_update(self):
        model = QLearner(alpha=.5, gamma=.8, epsilon=0, seed=42)
        model.values('s2')['negociar'] = 1.0
        q = model.update('s1', 'cooperar', reward=2, next_state='s2')
        self.assertAlmostEqual(q, 1.4)  # 0 + .5*(2 + .8*1)
        q2 = model.update('s1','cooperar',reward=2,next_state='s2',terminal=True)
        self.assertAlmostEqual(q2, 1.7)

    def test_parameters_validated(self):
        self.assertEqual(validate_params({'alpha': '.2', 'gamma': '.9', 'epsilon': '.3', 'episodes': 200})['episodes'], 200)
        for opts in ({'epsilon': -1}, {'gamma': 7}, {'alpha': 0}, {'episodes': 100000}):
            with self.assertRaises(ValueError):
                validate_params(opts)

    def test_offline_training_compares_to_random_with_holdout(self):
        model, report = train_agent(alpha=.3,gamma=.9,epsilon=.2,episodes=450,seed=42)
        evaluation = evaluate(model, episodes=150, seed=201111)
        self.assertEqual(report['episodes'],450)
        self.assertGreater(report['states_learned'],6)
        self.assertGreater(evaluation['learned']['avg_reward'],evaluation['random']['avg_reward'])

    def test_simulation_reproducible(self):
        def run():
            env=HouseSimulation(seed=5,horizon=6)
            sequence=[env.reset()]
            for action in ('cooperar','negociar','confrontar','observar','negociar','cooperar'):
                sequence.append(env.step(action))
            return sequence
        self.assertEqual(run(),run())

    def test_service_persistence_without_keys(self):
        path=Path(self.tmp.name)/'policy.json'
        service=RLService(path=path)
        result=service.train({'alpha':.2,'gamma':.8,'epsilon':.1,'episodes':200})
        self.assertEqual(result['llm_calls_for_training'],0)
        self.assertTrue(path.is_file())
        service.set_enabled(False)
        other=RLService(path=path)
        self.assertFalse(other.enabled)
        self.assertEqual(other.parameters['episodes'],200)
        self.assertIsNone(other.prepare('alex',None,0,8))
        other.set_enabled(True)
        self.assertIn(other.prepare('alex',None,0,8)['action'],('cooperar','negociar','confrontar','observar'))

    def test_integration_logs_strategy_and_public_feedback_only(self):
        service=RLService(path=Path(self.tmp.name)/'policy.json')
        sid=store.create_season(120)
        plan=service.prepare('alex',None,0,8)
        service.record(sid,'alex',plan)
        # Un pensamiento privado NO entra en RL.
        store.event(sid,'thought','Votaré por Luna',actor='dante',visibility='private',owner='dante')
        self.assertEqual(len(store.rl_trace(sid)),1)
        service.feedback(sid,'dante','alex','Gracias por la ayuda',8,1)
        logs=store.rl_trace(sid)
        self.assertEqual(len(logs),2)
        self.assertEqual(logs[0]['reward'],.6)
        self.assertFalse(any('Votaré' in json.dumps(r) for r in logs))
        service.feedback(sid,'luna','alex','Gracias',8,2)
        self.assertEqual(len(store.rl_trace(sid)),2) # una respuesta, un refuerzo

    def test_state_uses_public_speech_and_actual_initial_friendships(self):
        state=perceived_state('alex',{'actor':'valeria','body':'Juntos haremos esto'},0,8)
        self.assertEqual(state,encode_state('bienvenida','amistoso','amigo'))
        other=perceived_state('alex',{'actor':'dante','body':'No te creo, tramposo'},7,8)
        self.assertEqual(other,encode_state('tension','hostil','otro'))


if __name__ == '__main__':
    unittest.main()
