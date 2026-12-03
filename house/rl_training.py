"""Entrenamiento offline en episodios simulados: cero llamadas LLM."""
from __future__ import annotations
from .rl_agent import QLearner
from .rl_environment import HouseSimulation


def train_agent(*, alpha=.30, gamma=.90, epsilon=.20, episodes=500, seed=42):
    model = QLearner(alpha, gamma, epsilon, seed)
    rewards = []
    # Las semillas cambian por episodio, con reproducibilidad fija.
    for index in range(episodes):
        env = HouseSimulation(seed=seed + 1009 * index, horizon=6)
        state = env.reset()
        total = 0.0
        done = False
        while not done:
            action = model.choose(state, explore=True)
            next_state, reward, done = env.step(action)
            model.update(state, action, reward, next_state, terminal=done)
            total += reward
            state = next_state
        rewards.append(total)
    return model, {
        "episodes": episodes,
        "train_first_50": round(sum(rewards[:50]) / min(50, len(rewards)), 3),
        "train_last_50": round(sum(rewards[-50:]) / min(50, len(rewards)), 3),
        "states_learned": len(model.q),
    }
