"""Validaciones estáticas sin navegadores ni llamadas de pago."""
import re
import unittest
from pathlib import Path
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'


class ParseIDs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if 'id' in data:
            self.ids.add(data['id'])


class CinematicUITests(unittest.TestCase):
    def test_only_cinematic_view(self):
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertIn('id="introOverlay"', html)
        self.assertIn('id="castOnStage"', html)
        self.assertIn('id="galaOverlay"', html)
        self.assertNotIn('id="view-live"', html)
        self.assertNotIn('id="view-confessions"', html)
        self.assertNotIn('id="view-lab"', html)

    def test_frontend_element_ids_exist(self):
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        js = (WEB / 'app.js').read_text(encoding='utf-8')
        parser = ParseIDs()
        parser.feed(html)
        used = set(re.findall(r'\$\([\'\"]([\w-]+)[\'\"]\)', js))
        self.assertFalse(used - parser.ids, used - parser.ids)

    def test_all_characters_and_stage_assets_exist(self):
        for name in ('presentador', 'alex', 'valeria', 'dante', 'luna', 'house-icon'):
            p = WEB / 'assets' / (name + '.svg')
            self.assertTrue(p.is_file(), str(p))
            self.assertIn('<svg ', p.read_text(encoding='utf-8'))

    def test_rl_lab_is_integrated_with_unique_cinematic_view(self):
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        js = (WEB / 'app.js').read_text(encoding='utf-8')
        for identifier in ('rlAlpha', 'rlGamma', 'rlEpsilon', 'rlEpisodes',
                           'rlTrainBtn', 'rlDecisions', 'rlLearned', 'rlEnabled'):
            self.assertIn('id="'+identifier+'"', html)
        self.assertIn("'/api/rl/train'", js)
        self.assertIn("'/api/rl'", js)
        self.assertNotIn('id="view-live"', html)

    def test_intro_is_local_and_replay_does_not_start_season(self):
        js = (WEB / 'app.js').read_text(encoding='utf-8')
        intro_section = js[js.index('function renderIntro('):js.index('function setSpotlights(')]
        replay_section = js[js.index('async function replayEpisode('):js.index('function onIntroPrimary(')]
        self.assertNotIn('/api/start', intro_section[:intro_section.index('async function finishIntroAndStart(')])
        self.assertNotIn('/api/start', replay_section)
        self.assertIn("'/api/start'", js)


if __name__ == '__main__':
    unittest.main()
