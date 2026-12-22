import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from test_server import req, srv, wait_idle  # noqa: F401
from tiebreak import prompts
from tiebreak.settings import Settings

PKG = Path(__file__).parent.parent / "tiebreak"
KO = re.compile("[가-힣]")
EN_JS = (PKG / "static/en.js").read_text(encoding="utf-8")
EN, EN_ERRORS = (json.loads(re.search(rf"const {n} = (\{{.*?\n\}});", EN_JS, re.S).group(1)) for n in ("EN", "EN_ERRORS"))


def test_every_screen_text_has_english():
    found = set()

    class P(HTMLParser):
        def handle_data(self, data):
            found.add(data.strip())

        def handle_starttag(self, tag, attrs):
            found.update(v for k, v in attrs if v and k in ("aria-label", "title", "placeholder"))

    P().feed((PKG / "static/index.html").read_text(encoding="utf-8"))
    js = re.sub(r"/\*.*?\*/|(?<!:)//.*", "", (PKG / "static/app.js").read_text(encoding="utf-8"))
    found.update(re.findall(r'"([^"\n]*)"', js))
    for tpl in re.findall(r"`(\$\{(?:role|ROLE_KO\[[^\]]+\])\}[^`$]*)`", js):  # 역할 이름이 앞에 붙는 문구
        found.update(re.sub(r"^\$\{.*?\}", r, tpl) for r in prompts.ROLES["ko"].values())
    missing = {s for s in found if KO.search(s)} - set(EN)
    assert not missing


def test_every_server_error_has_english():
    src = "".join((PKG / f).read_text(encoding="utf-8") for f in ("server.py", "orchestrator.py", "adapters.py", "runner.py"))
    texts = re.findall(r'"error": f?"([^"]*)"|TurnResult\("error".*?f?"([^"]*)"\)|ValueError\(f"([^"]*)"|or f?"([^"]*)"', src)
    texts = [t for m in texts for t in m if KO.search(t)]
    assert len(texts) >= 10
    assert [t for t in texts if not any(k in t for k in EN_ERRORS)] == []


def test_placeholders_match():
    assert [k for k, v in EN.items() if sorted(re.findall(r"\{\d\}", k)) != sorted(re.findall(r"\{\d\}", v))] == []


@pytest.mark.parametrize("role", ["answer", "review", "rebut"])
def test_english_prompts_have_no_korean(role):
    text = prompts.intro("claude", "en") + prompts.instruction("claude", role, True, "en") + "".join(prompts.WORDS["en"].values())
    assert not KO.search(text) and "{" not in text and "language of the user's last message" in text


def test_language_setting_reaches_page_models_and_export(srv):  # noqa: F811
    assert b'<html lang="ko">' in req(srv, "GET", "/").body  # 기본은 한국어
    assert req(srv, "POST", "/api/settings", {"lang": "fr"}).status == 400
    assert req(srv, "POST", "/api/settings", {"lang": "en"}).status == 200
    assert b'<html lang="en">' in req(srv, "GET", "/").body
    req(srv, "POST", "/api/send", {"text": "why?", "mode": "single", "answerer": "claude"})
    wait_idle(srv)
    review = srv["ad"]["gemini"].calls[0][0]
    assert "<User>\nwhy?\n</User>" in review and "<Claude answer>" in review and "Role: review" in review and not KO.search(review)
    assert "## Claude (answer)" in req(srv, "GET", "/api/export").body.decode()


def test_unknown_saved_language_falls_back(tmp_path):
    (tmp_path / "settings.json").write_text('{"lang": "fr"}', encoding="utf-8")
    assert Settings.load(tmp_path).lang == "ko"
