"""`.env` loading. It shipped as .env.example from T1 but nothing read it, so keys
lived only as long as one shell session."""
from src.env import load_env, parse_env


def test_parses_comments_blanks_quotes_and_export():
    parsed = parse_env('''
# a comment
GROQ_API_KEY=gsk_abc123

export CLOUDFLARE_API_TOKEN="tok with spaces"
CLOUDFLARE_ACCOUNT_ID='928dca6f'
TRAILING=value # inline comment
EMPTY=
NOT_A_PAIR
''')
    assert parsed["GROQ_API_KEY"] == "gsk_abc123"
    assert parsed["CLOUDFLARE_API_TOKEN"] == "tok with spaces"
    assert parsed["CLOUDFLARE_ACCOUNT_ID"] == "928dca6f"
    assert parsed["TRAILING"] == "value"
    assert parsed["EMPTY"] == ""
    assert "NOT_A_PAIR" not in parsed


def test_real_environment_wins_so_a_shell_key_overrides_the_file(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    p.write_text("GROQ_API_KEY=from_file\nCLOUDFLARE_API_TOKEN=also_from_file\n")
    monkeypatch.setenv("GROQ_API_KEY", "from_shell")
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    applied = load_env(p)
    import os
    assert os.environ["GROQ_API_KEY"] == "from_shell"
    assert os.environ["CLOUDFLARE_API_TOKEN"] == "also_from_file"
    assert applied == ["CLOUDFLARE_API_TOKEN"]


def test_missing_file_is_not_an_error(tmp_path):
    assert load_env(tmp_path / "nope.env") == []


def test_example_file_names_exactly_the_vars_the_slate_needs():
    import re
    from pathlib import Path
    text = Path(__file__).resolve().parent.parent.joinpath(".env.example").read_text()
    keys = {k for k in parse_env(text)}
    assert {"GROQ_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"} <= keys
