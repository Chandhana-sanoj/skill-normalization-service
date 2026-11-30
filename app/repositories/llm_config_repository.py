
import psycopg
from psycopg.types.json import Jsonb

from app.core.config import DB_CONFIG


class LLMConfigRepository:

    def __init__(self):
        self.db_config = DB_CONFIG

    def get_by_organization(self, organization_id: int) -> dict | None:
        query = """
            SELECT
                id,
                organization_id,
                provider,
                model,
                api_key_encrypted,
                base_url,
                verification_status,
                is_enabled,
                verified_at,
                created_at,
                updated_at
            FROM public.organization_llm_config
            WHERE organization_id = %s;
        """

        with psycopg.connect(**self.db_config) as conn:
            with conn.cursor() as cur:
                cur.execute(query, (organization_id,))
                row = cur.fetchone()

        if not row:
            return None

        return {
            "id": row[0],
            "organization_id": row[1],
            "provider": row[2],
            "model": row[3],
            "api_key_encrypted": row[4],
            "base_url": row[5],
            "verification_status": row[6],
            "is_enabled": row[7],
            "verified_at": row[8],
            "created_at": row[9],
            "updated_at": row[10],
        }

    def save(
        self,
        organization_id: int,
        provider: str,
        model: str,
        api_key_encrypted: str | None,
        base_url: str | None,
        verification_status: str = "unverified",
        is_enabled: bool = False,
    ) -> dict:

        query = """
            INSERT INTO public.organization_llm_config (
                organization_id,
                provider,
                model,
                api_key_encrypted,
                base_url,
                verification_status,
                is_enabled
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (organization_id)
            DO UPDATE SET
                provider = EXCLUDED.provider,
                model = EXCLUDED.model,
                api_key_encrypted = EXCLUDED.api_key_encrypted,
                base_url = EXCLUDED.base_url,
                verification_status = EXCLUDED.verification_status,
                is_enabled = EXCLUDED.is_enabled,
                verified_at = CASE
                    WHEN EXCLUDED.verification_status = 'verified'
                    THEN NOW()
                    ELSE NULL
                END,
                updated_at = NOW()
            RETURNING
                id,
                organization_id,
                provider,
                model,
                base_url,
                verification_status,
                is_enabled,
                verified_at,
                updated_at;
        """

        with psycopg.connect(**self.db_config) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        organization_id,
                        provider,
                        model,
                        api_key_encrypted,
                        base_url,
                        verification_status,
                        is_enabled,
                    ),
                )
                row = cur.fetchone()

        return {
            "id": row[0],
            "organization_id": row[1],
            "provider": row[2],
            "model": row[3],
            "base_url": row[4],
            "verification_status": row[5],
            "is_enabled": row[6],
            "verified_at": row[7],
            "updated_at": row[8],
        }

    def delete_with_history(
        self,
        organization_id: int,
        changed_by_user_id: int | None,
        changed_by_role: str,
        previous_config: dict | None,
        reason: str | None = None,
    ) -> bool:
        """Delete the organization's custom LLM config and record the reset in history.

        Both operations run in a single transaction.
        Returns True if a row was deleted, False if the org had no custom config.
        """

        delete_query = """
            DELETE FROM public.organization_llm_config
            WHERE organization_id = %s
            RETURNING provider, model;
        """

        history_query = """
            INSERT INTO public.llm_config_history (
                organization_id,
                changed_by_user_id,
                changed_by_role,
                previous_config,
                new_config,
                change_type,
                verification_status,
                reason
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
        """

        with psycopg.connect(**self.db_config) as conn:
            with conn.cursor() as cur:
                cur.execute(delete_query, (organization_id,))
                deleted = cur.fetchone()

                if deleted:
                    cur.execute(
                        history_query,
                        (
                            organization_id,
                            changed_by_user_id,
                            changed_by_role,
                            Jsonb(previous_config) if previous_config else None,
                            Jsonb({"provider": "groq", "model": "system_default"}),
                            "reset_to_default",
                            "unverified",
                            reason,
                        ),
                    )

        return bool(deleted)

    def save_history(
        self,
        organization_id: int,
        changed_by_user_id: int | None,
        changed_by_role: str,
        previous_config: dict | None,
        new_config: dict,
        change_type: str,
        verification_status: str,
        reason: str | None = None,
    ) -> None:

        query = """
            INSERT INTO public.llm_config_history (
                organization_id,
                changed_by_user_id,
                changed_by_role,
                previous_config,
                new_config,
                change_type,
                verification_status,
                reason
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
        """

        with psycopg.connect(**self.db_config) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        organization_id,
                        changed_by_user_id,
                        changed_by_role,
                        Jsonb(previous_config) if previous_config else None,
                        Jsonb(new_config),
                        change_type,
                        verification_status,
                        reason,
                    ),
                )

    def get_history(
        self,
        organization_id: int,
        limit: int = 50,
    ) -> list[dict]:

        query = """
            SELECT
                id,
                organization_id,
                changed_by_user_id,
                changed_by_role,
                previous_config,
                new_config,
                change_type,
                verification_status,
                reason,
                created_at
            FROM public.llm_config_history
            WHERE organization_id = %s
            ORDER BY created_at DESC
            LIMIT %s;
        """

        with psycopg.connect(**self.db_config) as conn:
            with conn.cursor() as cur:
                cur.execute(query, (organization_id, limit))
                rows = cur.fetchall()

        return [
            {
                "id": row[0],
                "organization_id": row[1],
                "changed_by_user_id": row[2],
                "changed_by_role": row[3],
                "previous_config": row[4],
                "new_config": row[5],
                "change_type": row[6],
                "verification_status": row[7],
                "reason": row[8],
                "created_at": row[9],
            }
            for row in rows
        ]
    def save_with_history(
        self,
        organization_id: int,
        provider: str,
        model: str,
        api_key_encrypted: str | None,
        base_url: str | None,
        verification_status: str,
        is_enabled: bool,
        changed_by_user_id: int | None,
        changed_by_role: str,
        previous_config: dict | None,
        new_config: dict,
        change_type: str,
        reason: str | None = None,
    ) -> dict:

        config_query = """
            INSERT INTO public.organization_llm_config (
                organization_id,
                provider,
                model,
                api_key_encrypted,
                base_url,
                verification_status,
                is_enabled
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (organization_id)
            DO UPDATE SET
                provider = EXCLUDED.provider,
                model = EXCLUDED.model,
                api_key_encrypted = EXCLUDED.api_key_encrypted,
                base_url = EXCLUDED.base_url,
                verification_status = EXCLUDED.verification_status,
                is_enabled = EXCLUDED.is_enabled,
                verified_at = CASE
                    WHEN EXCLUDED.verification_status = 'verified'
                    THEN NOW()
                    ELSE NULL
                END,
                updated_at = NOW()
            RETURNING
                id, organization_id, provider, model, base_url,
                verification_status, is_enabled, verified_at, updated_at;
        """

        history_query = """
            INSERT INTO public.llm_config_history (
                organization_id,
                changed_by_user_id,
                changed_by_role,
                previous_config,
                new_config,
                change_type,
                verification_status,
                reason
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
        """

        with psycopg.connect(**self.db_config) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    config_query,
                    (
                        organization_id,
                        provider,
                        model,
                        api_key_encrypted,
                        base_url,
                        verification_status,
                        is_enabled,
                    ),
                )

                row = cur.fetchone()

                cur.execute(
                    history_query,
                    (
                        organization_id,
                        changed_by_user_id,
                        changed_by_role,
                        Jsonb(previous_config) if previous_config else None,
                        Jsonb(new_config),
                        change_type,
                        verification_status,
                        reason,
                    ),
                )

        return {
            "id": row[0],
            "organization_id": row[1],
            "provider": row[2],
            "model": row[3],
            "base_url": row[4],
            "verification_status": row[5],
            "is_enabled": row[6],
            "verified_at": row[7],
            "updated_at": row[8],
        }