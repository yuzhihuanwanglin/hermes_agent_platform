import re
import stat

import pytest

from scripts import setup_env


def test_setup_env_writes_secret_settings_without_overwriting(
    tmp_path,
    monkeypatch,
    capsys,
):
    template = tmp_path / ".env.example"
    target = tmp_path / ".env"
    template.write_text(
        "ADMIN_API_KEY=\n"
        "OPENCODE_PASSWORD=\n"
        "MODEL_CREDENTIAL_ENCRYPTION_KEY=\n"
        "OPENAI_API_KEY=\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(setup_env, "TEMPLATE", template)
    monkeypatch.setattr(setup_env, "TARGET", target)
    monkeypatch.setattr(
        setup_env.secrets,
        "token_urlsafe",
        lambda size: "A" * ((size * 4 + 2) // 3),
    )
    monkeypatch.setattr(setup_env.secrets, "token_bytes", lambda size: b"x" * size)

    setup_env.main()

    values = dict(
        line.split("=", 1)
        for line in target.read_text(encoding="utf-8").splitlines()
    )
    assert len(values["ADMIN_API_KEY"]) >= 64
    assert len(values["OPENCODE_PASSWORD"]) >= 40
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}=", values["MODEL_CREDENTIAL_ENCRYPTION_KEY"])
    assert values["OPENAI_API_KEY"] == ""
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert values["ADMIN_API_KEY"] not in capsys.readouterr().out

    with pytest.raises(SystemExit, match="refusing to overwrite"):
        setup_env.main()
