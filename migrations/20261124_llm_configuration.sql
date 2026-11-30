
-- Organization-specific LLM configuration
CREATE TABLE IF NOT EXISTS public.organization_llm_config (
    id BIGSERIAL PRIMARY KEY,

    organization_id BIGINT NOT NULL UNIQUE
        REFERENCES public.organization(id) ON DELETE CASCADE,

    provider TEXT NOT NULL
        CHECK (provider IN (
            'groq',
            'openai',
            'gemini',
            'anthropic',
            'ollama',
            'custom'
        )),

    model TEXT NOT NULL,
    api_key_encrypted TEXT,
    base_url TEXT,

    verification_status TEXT NOT NULL DEFAULT 'unverified'
        CHECK (verification_status IN (
            'unverified',
            'verified',
            'invalid',
            'deprecated',
            'unavailable',
            'unable_to_verify'
        )),

    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,

    verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- Configuration change history
CREATE TABLE IF NOT EXISTS public.llm_config_history (
    id BIGSERIAL PRIMARY KEY,

    organization_id BIGINT NOT NULL
        REFERENCES public.organization(id) ON DELETE CASCADE,

    changed_by_user_id BIGINT,
    changed_by_role TEXT NOT NULL
        CHECK (changed_by_role IN ('super_admin', 'org_admin')),

    previous_config JSONB,
    new_config JSONB NOT NULL,

    change_type TEXT NOT NULL,
    verification_status TEXT,

    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


CREATE INDEX IF NOT EXISTS idx_llm_config_history_org
ON public.llm_config_history(organization_id, created_at DESC);
