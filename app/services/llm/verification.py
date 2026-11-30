
from app.services.llm.factory import get_llm_provider


def verify_provider(
    provider: str,
    api_key: str | None,
    model: str,
    base_url: str | None = None,
) -> dict:

    try:
        llm = get_llm_provider(
            provider=provider,
            api_key=api_key,
            model=model,
            base_url=base_url,
        )

        # Small controlled request to verify connectivity and output.
        result = llm.suggest("Python")

        required_fields = {
            "name",
            "description",
            "category",
            "aliases",
        }

        if not isinstance(result, dict) or set(result) != required_fields:
            return {
                "status": "invalid",
                "message": "Provider returned an unexpected response format.",
            }

        return {
            "status": "verified",
            "message": "Provider connection and model verification successful.",
        }

    except ValueError:
        return {
            "status": "invalid",
            "message": "Provider configuration or response is invalid.",
        }

    except RuntimeError:
        return {
            "status": "unavailable",
            "message": "Provider or model is currently unavailable.",
        }

    except Exception:
        return {
            "status": "unable_to_verify",
            "message": "Provider verification could not be completed.",
        }
