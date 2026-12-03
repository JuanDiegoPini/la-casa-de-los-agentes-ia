"""Q-Learning tabular con política epsilon-greedy, librería estándar."""
from __future__ import annotations
import random
from .rl_environment import ACTIONS


class QLearner:
    def __init__(self, alpha=.30, gamma=.90, epsilon=.20, seed=42, table=None):
        self.alpha = float(alpha)
        self.gamma = float(gamma)
        self.epsilon = float(epsilon)
        self.random = random.Random(seed)
        self.q = {str(state): {a: float(values.get(a, 0)) for a in ACTIONS}
                  for state, values in (table or {}).items()}

    def values(self, state):
        return self.q.setdefault(state, {action: 0.0 for action in ACTIONS})

    def choose(self, state, explore=True):
        values = self.values(state)
        if explore and self.random.random() < self.epsilon:
            return self.random.choice(ACTIONS)
        # Empates estables para que la demo sea reproducible.
        return max(ACTIONS, key=lambda action: values[action])

    def update(self, state, action, reward, next_state, terminal=False):
        before = self.values(state)[action]
        future = 0.0 if terminal else max(self.values(next_state).values())
        after = before + self.alpha * (float(reward) + self.gamma * future - before)
        self.values(state)[action] = after
        return after
