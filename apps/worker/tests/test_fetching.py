"""The SSRF guard.

Without this check, "scrape this URL" lets anyone reach the Docker network and
the cloud metadata endpoint through our server. These are the cases that matter.
"""

import pytest

from worker.fetching import UnsafeUrl, assert_public_http_url


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:8000/api/v1/companies",
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata
        "http://10.0.0.5/internal",
        "http://192.168.1.1/",
        "http://[::1]/",
        "http://postgres:5432/",  # a compose service name
        "file:///etc/passwd",
        "ftp://example.com/",
    ],
)
def test_non_public_targets_are_refused(url: str) -> None:
    with pytest.raises(UnsafeUrl):
        assert_public_http_url(url)


def test_a_public_https_url_is_allowed() -> None:
    assert_public_http_url("https://example.com/about")


def test_unresolvable_hostnames_are_refused() -> None:
    with pytest.raises(UnsafeUrl):
        assert_public_http_url("https://no-such-host.invalid/")


def test_the_dev_flag_opens_loopback_only() -> None:
    assert_public_http_url("http://127.0.0.1:4101/", allow_loopback=True)
    for url in ("http://169.254.169.254/", "http://10.0.0.5/", "http://192.168.1.1/"):
        with pytest.raises(UnsafeUrl):
            assert_public_http_url(url, allow_loopback=True)


def test_the_dev_flag_is_ignored_outside_local(monkeypatch) -> None:
    from worker import fetching
    from worker.config import WorkerConfig

    monkeypatch.setattr(
        "worker.config.get_settings",
        lambda: WorkerConfig(environment="production", fetch_allow_loopback=True),
    )
    assert fetching.loopback_allowed() is False
    with pytest.raises(UnsafeUrl):
        assert_public_http_url("http://127.0.0.1/")
