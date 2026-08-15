from airanks_acp_agent.api import normalize_hostname
from airanks_acp_agent.agent import format_domain, format_search


def test_normalize_hostname_strips_scheme_and_www():
    assert normalize_hostname("https://www.Stripe.com/foo") == "stripe.com"
    assert normalize_hostname("stripe.com") == "stripe.com"


def test_normalize_hostname_rejects_non_hosts():
    assert normalize_hostname("payment processing") is None  # multi-word -> search
    assert normalize_hostname("localhost") is None
    assert normalize_hostname("127.0.0.1") is None
    assert normalize_hostname("no-dot") is None
    assert normalize_hostname("") is None


def test_format_domain_includes_score_and_ai_files():
    payload = {
        "data": {
            "hostname": "stripe.com",
            "air_score": 8,
            "percentile": 0.92,
            "tracked": True,
            "occurrences": 143,
            "phrases_count": 12,
            "brands_count": 4,
            "summary": "Frequently cited for payment processing.",
            "ai_files": {
                "status": "ready",
                "llms_txt": True,
                "ai_txt": False,
                "robots_txt": True,
                "robots_ai_agents": {"GPTBot": "allowed", "CCBot": "blocked"},
            },
        }
    }
    out = format_domain("stripe.com", payload)
    assert "8/10" in out
    assert "92nd percentile" in out
    assert "llms.txt ✓" in out
    assert "ai.txt ✗" in out
    assert "blocks: CCBot" in out


def test_format_search_lists_top_matches():
    payload = {"data": {"domains": [{"hostname": "stripe.com", "air_score": 8}], "brands": [], "phrases": []}}
    out = format_search("payments", payload)
    assert "stripe.com (8/10)" in out


def test_format_search_empty():
    out = format_search("zzz", {"data": {"domains": [], "brands": [], "phrases": []}})
    assert "No AIR results" in out


if __name__ == "__main__":
    test_normalize_hostname_strips_scheme_and_www()
    test_normalize_hostname_rejects_non_hosts()
    test_format_domain_includes_score_and_ai_files()
    test_format_search_lists_top_matches()
    test_format_search_empty()
    print("ok")
