"""Evaluación offline con escenarios distintos de entrenamiento."""
from __future__ import annotations
import random
from .rl_environment import HouseSimulation, ACTIONS


def evaluate(model, episodes=120, seed=40404):
    def run(which):
        scores = []
        positive_episodes = 0
        for i in range(episodes):
            env = HouseSimulation(seed=seed + 409 * i, horizon=6)
            rng = random.Random(seed + 409 * i + 17)
            state = env.reset()
            total = 0.0
            for _ in range(6):
                if which == "learned":
                    action = model.choose(state, explore=False)
                else:
                    action = rng.choice(ACTIONS)
                state, reward, done = env.step(action)
                total += reward
                if done:
                    break
            scores.append(total)
            positive_episodes += total > 0
        return {
            "avg_reward": round(sum(scores) / len(scores), 3),
            "positive_percent": round(100 * positive_episodes / len(scores), 1)
        }
    return {"learned": run("learned"), "random": run("random"), "evaluation_episodes": episodes,
            "note": "Resultados en un simulador local hipotético; no son victorias en el reality real."}
