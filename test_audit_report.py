from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase

from foresight_audit_report import DEMO, render_report, summarize


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class AuditReportTests(TestCase):
    def test_graph_and_trace_use_same_number_of_steps(self):
        p = Tags()
        p.feed(render_report(DEMO, steps=3, seed=0, seeds=2))
        self.assertEqual(sum(name == 'details' for name, _ in p.tags), 9)
        for tag, attrs in p.tags:
            if tag == 'polyline':
                self.assertEqual(len(attrs['points'].split()), 4)
        self.assertEqual(sum(name == 'polyline' for name, _ in p.tags), 6)

    def test_text_inputs_are_escaped_and_report_is_offline(self):
        page = render_report([('<script>label</script>', '<img src=x onerror=alert(1)>')],
                             steps=1, seed=0, seeds=1, context=['<b>test</b>'])
        p = Tags()
        p.feed(page)
        self.assertFalse(any(tag in ('script', 'img', 'iframe', 'link') for tag, _ in p.tags))
        self.assertIn('&lt;b&gt;test&lt;/b&gt;', page)
        self.assertIn('&lt;img src=x', page)

    def test_demo_matches_replicated_lexical_effect(self):
        base, _, opposite = [summarize(c, steps=4, seeds=6, context=()) for _, c in DEMO]
        self.assertEqual(base, opposite)

    def test_cli_writes_html_and_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'audit.html'
            cmd = [sys.executable, '-B', '-m', 'foresight_audit_report', '--demo',
                   '--steps', '2', '--runs', '3', '--output', str(path)]
            subprocess.run(cmd, check=True, capture_output=True)
            data = path.read_bytes()
            self.assertIn('Контртеза'.encode(), data)
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            self.assertEqual(path.read_bytes(), data)
