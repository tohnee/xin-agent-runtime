# Xin Agent Runtime Enterprise TDD Development Plan

> Status: Draft implementation plan  
> Scope: AgentScope execution kernel plus XRuntime enterprise extension  
> Audience: runtime maintainers, platform engineers, security reviewers, QA  
> Goal: convert the current enterprise-grade runtime skeleton into a production
> runtime through test-driven implementation and acceptance gates.

## 1. Purpose

This document turns the architecture review into an executable development and
TDD plan. The focus is not to add isolated features, but to close production
loops around identity, tenancy, execution state, storage, sandboxing, model
governance, knowledge governance, protocol compatibility, observability, and
operations.

A phase is considered complete only when:

1. The failing tests for the target behavior were written first.
2. The implementation passes unit, integration, negative, and acceptance tests.
3. The behavior is observable through run state, audit, metrics, or logs.
4. Documentation and operational notes are updated.
5. The implementation remains compatible with the AgentScope/XRuntime boundary.

## 2. Architecture principles

### 2.1 Preserve the AgentScope/XRuntime boundary

AgentScope remains the execution kernel:

- Agent execution and event stream.
- Model abstraction and formatters.
- Toolkit and built-in tools.
- Workspace abstractions.
- Storage and message-bus interfaces.
- FastAPI service primitives.
- Middleware hooks.

XRuntime remains the enterprise extension:

- Protocol adapters.
- Gateway authentication and rate limits.
- Tenant, RBAC, and ABAC policy.
- Runtime execution plan resolution.
- Workspace and sandbox governance.
- Model, budget, and knowledge governance.
- Audit, metrics, tracing, and deployment assembly.

AgentScope must not import XRuntime. XRuntime may depend on AgentScope public
APIs.

### 2.2 Treat RuntimeExecutionPlan as the governance contract

Protocol adapters parse external requests into an internal request. The plan
builder resolves that request into a policy-tightened execution plan. Downstream
runtime code must consume the plan instead of re-parsing protocol metadata.

Required policy resolution areas:

- Tenant binding from authenticated principal.
- User and service-account identity.
- Model selection and fallback policy.
- Tool allow/deny policy.
- Workspace backend and mount policy.
- Sandbox and network policy.
- Knowledge-base scope.
- Budget and quota.
- Approval requirements.
- Observability labels and trace context.

### 2.3 Use PostgreSQL for durable enterprise state

Redis remains appropriate for:

- Pub/Sub.
- Replay streams.
- Distributed locks.
- Short-lived queues.
- Ephemeral cache.

Durable enterprise state should move to PostgreSQL:

- Tenants and users.
- Memberships and roles.
- Agents and sessions.
- Runs and run steps.
- Audit events.
- Policy definitions and decisions.
- Usage and billing records.
- Knowledge metadata.
- Credential metadata and secret references.

### 2.4 Every production behavior needs an acceptance test

For each phase, this document lists:

- Code scope.
- TDD tests.
- Acceptance tests.
- Completion criteria.

Acceptance tests represent user-visible or operator-visible proof that a
capability is production-ready.

## 3. Global test strategy

### 3.1 Test layout

Recommended test layout:

```text
tests/
  unit/
    agentscope/
    xruntime/
  integration/
    storage/
    message_bus/
    gateway/
    workspace/
    protocol/
  security/
    auth/
    tenant/
    sandbox/
    tools/
    knowledge/
  e2e/
    anthropic/
    claude_code/
    opencode/
    openai_compatible/
  perf/
  fixtures/
    protocol/
    policy/
    knowledge/
```

### 3.2 Pytest markers

Add or maintain these markers:

```text
unit: fast unit tests
integration: tests requiring local services
security: boundary and abuse tests
e2e: full-path end-to-end tests
perf: performance and load tests
redis: requires Redis
postgres: requires PostgreSQL
docker: requires Docker
network: requires network
real_keys: requires real provider API keys
```

### 3.3 PR test gates

Every PR must run:

```bash
pre-commit run --all-files
pytest tests
```

Feature PRs should additionally run the smallest focused suite, for example:

```bash
pytest tests/unit/xruntime/test_policy_engine.py -q
pytest tests/integration/gateway/test_runtime_plan.py -q
pytest tests/security/sandbox -q
```

### 3.4 Acceptance test naming

Acceptance tests should use an `acceptance_` prefix when they verify a complete
production behavior:

```text
tests/e2e/acceptance/test_run_lifecycle.py
tests/security/acceptance/test_tenant_isolation.py
tests/e2e/acceptance/test_anthropic_sdk_compat.py
```

## 4. Phase 0: Baseline freeze and test infrastructure

### 4.1 Goal

Freeze the current runtime contract before invasive refactors. Establish test
structure, protocol snapshots, and acceptance-test conventions.

### 4.2 Code scope

- `pyproject.toml`
- `tests/conftest.py`
- `tests/fixtures/`
- `docs/xruntime/`
- Optional CI files under `.github/`

### 4.3 TDD tests

Create these tests before changing behavior:

1. `tests/unit/agentscope/test_agent_contract.py`
   - `test_agent_constructor_keeps_public_contract`
   - `test_agent_reply_stream_yields_events`
2. `tests/unit/agentscope/test_app_contract.py`
   - `test_create_app_requires_storage_bus_workspace`
   - `test_create_app_accepts_extra_agent_middlewares`
3. `tests/unit/xruntime/test_extension_contract.py`
   - `test_default_adapters_registered`
   - `test_extension_returns_middleware_factory`
4. `tests/unit/xruntime/test_plan_contract.py`
   - `test_runtime_execution_plan_serializes_expected_fields`
   - `test_allowed_tools_can_only_tighten_with_tenant_allowlist`
5. `tests/security/auth/test_auth_baseline.py`
   - `test_auth_middleware_fails_closed_without_keys`

### 4.4 Acceptance tests

1. `tests/e2e/acceptance/test_runtime_smoke.py`
   - Start the app with fake storage, fake bus, and local workspace.
   - Create an agent/session.
   - Send a basic chat request.
   - Assert a terminal reply event is observed.

2. `tests/e2e/acceptance/test_xruntime_routes.py`
   - Mount XRuntime adapters.
   - Assert `/v1/messages`, `/v1/claude-code/query`, and `/v1/opencode` are
     registered.
   - Assert each route rejects malformed requests with deterministic errors.

3. `tests/e2e/acceptance/test_protocol_snapshots.py`
   - Feed fixed protocol fixtures.
   - Assert serialized streams match approved snapshots.

### 4.5 Completion criteria

- Baseline tests pass.
- Protocol fixture directory exists.
- Test markers are documented.
- CI can run unit, integration, security, and optional e2e groups separately.

## 5. Phase 1: Run and step execution state machine

### 5.1 Goal

Make every agent execution queryable, recoverable, auditable, and observable
through durable `RunRecord` and `RunStepRecord` state.

### 5.2 Code scope

Add:

```text
src/agentscope/app/storage/_model/_run.py
src/agentscope/app/storage/_model/_run_step.py
src/agentscope/app/_service/_run.py
src/agentscope/app/_router/_run.py
src/agentscope/app/_manager/_run_reaper.py
```

Modify:

```text
src/agentscope/app/storage/_base.py
src/agentscope/app/storage/_redis_storage.py
src/agentscope/app/_service/_chat.py
src/agentscope/app/_lifespan.py
src/agentscope/app/_router/__init__.py
src/xruntime/_gateway/_extension.py
```

### 5.3 Required models

`RunStatus`:

```text
created, queued, running, waiting_user, waiting_external_tool,
cancelling, cancelled, failed, succeeded, expired
```

`StepStatus`:

```text
created, running, waiting_approval, succeeded, failed, cancelled, skipped
```

`RunRecord` required fields:

- `id`
- `tenant_id`
- `user_id`
- `agent_id`
- `session_id`
- `status`
- `idempotency_key`
- `trace_id`
- `parent_run_id`
- `protocol`
- `plan`
- `error`
- timestamps

`RunStepRecord` required fields:

- `id`
- `run_id`
- `tenant_id`
- `session_id`
- `type`
- `status`
- `input`
- `output`
- `error`
- `policy_decision_id`
- timestamps

### 5.4 TDD tests

Unit tests:

1. `test_run_record_defaults`
2. `test_run_status_transition_valid`
3. `test_run_status_transition_invalid`
4. `test_step_record_model_call_lifecycle`
5. `test_step_record_tool_call_lifecycle`
6. `test_idempotency_key_reuses_existing_run`
7. `test_run_failure_records_structured_error`
8. `test_run_cancel_transition`
9. `test_run_expiry_transition`
10. `test_run_cannot_leave_terminal_state`

Integration tests:

1. `test_chat_service_creates_run_record`
2. `test_reply_end_marks_run_succeeded`
3. `test_model_error_marks_run_failed`
4. `test_cancel_dispatcher_marks_run_cancelled`
5. `test_wakeup_resume_same_run_when_waiting`
6. `test_session_lock_prevents_concurrent_runs`
7. `test_tool_call_creates_step_record`
8. `test_model_call_creates_step_record`
9. `test_external_execution_waits_and_resumes`
10. `test_run_reaper_expires_stale_running_runs`

### 5.5 Acceptance tests

1. `tests/e2e/acceptance/test_run_lifecycle.py`
   - Send a chat request.
   - Query `/runs/{run_id}`.
   - Assert status transitions from `created` or `running` to `succeeded`.
   - Query `/runs/{run_id}/steps`.
   - Assert at least one model-call step exists.

2. `tests/e2e/acceptance/test_run_failure_visibility.py`
   - Inject a model error.
   - Assert run status is `failed`.
   - Assert structured error includes code, message, and failed step id.
   - Assert the client stream receives an error or terminal failure frame.

3. `tests/e2e/acceptance/test_run_cancellation.py`
   - Start a long-running tool call.
   - Cancel the run.
   - Assert run status is `cancelled`.
   - Assert active task is stopped.
   - Assert no later step is marked `succeeded` after cancellation.

4. `tests/e2e/acceptance/test_run_idempotency.py`
   - Submit the same request twice with the same idempotency key.
   - Assert only one run is created.
   - Assert both responses reference the same run id.

### 5.6 Completion criteria

- Every chat execution has a run id.
- Every model/tool/approval/external-execution operation has a step id.
- Run terminal states are complete and immutable.
- Gateway responses include `x-run-id` and `x-trace-id`.
- Failures are queryable, not only logged.

## 6. Phase 2: PostgreSQL durable enterprise state

### 6.1 Goal

Introduce PostgreSQL as the durable enterprise state store while preserving
Redis for bus, lock, replay, and cache use cases.

### 6.2 Code scope

Add:

```text
src/xruntime/_runtime/_db/_engine.py
src/xruntime/_runtime/_db/_models.py
src/xruntime/_runtime/_db/_repository.py
src/xruntime/_runtime/_db/_migrations.py
src/agentscope/app/storage/_postgres_storage.py
```

Modify:

```text
src/agentscope/app/storage/_base.py
src/xruntime/_server.py
src/xruntime/_config.py
```

### 6.3 Required tables

- `tenants`
- `users`
- `tenant_memberships`
- `agents`
- `sessions`
- `runs`
- `run_steps`
- `audit_events`
- `policy_decisions`
- `credentials`
- `model_usage_events`
- `knowledge_bases`
- `documents`
- `document_chunks`

### 6.4 TDD tests

Unit tests:

1. `test_postgres_models_schema`
2. `test_tenant_repository_crud`
3. `test_run_repository_crud`
4. `test_audit_repository_append_only`
5. `test_credential_secret_reference_not_plaintext`
6. `test_repository_requires_tenant_scope`
7. `test_migration_plan_is_ordered`

Integration tests:

1. `test_postgres_storage_create_agent_session_run`
2. `test_postgres_storage_transaction_rollback`
3. `test_run_and_event_outbox_transaction`
4. `test_tenant_query_scoping`
5. `test_migration_upgrade_from_empty_db`
6. `test_migration_is_idempotent`
7. `test_postgres_storage_lifespan_closes_pool`
8. `test_postgres_storage_supports_pagination`

Security tests:

1. `test_cross_tenant_session_query_denied`
2. `test_cross_tenant_run_query_denied`
3. `test_cross_tenant_audit_query_denied`
4. `test_query_without_tenant_scope_denied`

### 6.5 Acceptance tests

1. `tests/e2e/acceptance/test_postgres_runtime_path.py`
   - Start runtime with PostgreSQL storage.
   - Create tenant, user, agent, session, and run.
   - Assert all durable records exist after process restart.

2. `tests/e2e/acceptance/test_postgres_redis_split.py`
   - Store durable run/session data in PostgreSQL.
   - Publish stream events through Redis.
   - Restart Redis.
   - Assert durable run/session data remains queryable.

3. `tests/e2e/acceptance/test_migration_upgrade.py`
   - Start with an empty database.
   - Run migrations.
   - Run runtime smoke test.
   - Run migrations again.
   - Assert no duplicate objects or failures.

4. `tests/security/acceptance/test_durable_tenant_isolation.py`
   - Create two tenants with users and runs.
   - Query tenant A data using tenant B principal.
   - Assert all attempts are denied and audited.

### 6.6 Completion criteria

- PostgreSQL-backed runtime passes full chat e2e.
- Redis is no longer the only source of durable truth.
- Tenant-scoped queries are enforced.
- Migrations are idempotent.
- Backup and restore notes exist.

## 7. Phase 3: Production IAM, RBAC, and ABAC

### 7.1 Goal

Replace lightweight in-memory identity stores with production-capable identity,
membership, and resource-policy enforcement.

### 7.2 Code scope

Add:

```text
src/xruntime/_runtime/_iam/_oidc.py
src/xruntime/_runtime/_iam/_api_keys.py
src/xruntime/_runtime/_iam/_service_accounts.py
src/xruntime/_runtime/_iam/_principal.py
src/xruntime/_runtime/_policy/_engine.py
src/xruntime/_runtime/_policy/_models.py
src/xruntime/_runtime/_policy/_repository.py
src/xruntime/_runtime/_policy/_decision.py
src/xruntime/_runtime/_policy/_abac.py
```

Modify:

```text
src/xruntime/_gateway/_auth.py
src/xruntime/_runtime/_tenant/_policy.py
src/xruntime/_runtime/_tenant/_store.py
src/xruntime/_gateway/_plan.py
src/xruntime/_gateway/_extension.py
```

### 7.3 Required behavior

- API keys are hashed at rest.
- API keys support scopes, expiry, revocation, and last-used tracking.
- JWT validation supports OIDC/JWKS, issuer, audience, expiry, and algorithm
  restrictions.
- Tenant memberships are persisted.
- Policies evaluate principal, action, resource, and request context.
- Resource tenant mismatch is denied.
- Policy decisions are persisted and linked to run/step when applicable.

### 7.4 TDD tests

Authentication tests:

1. `test_api_key_hash_verify`
2. `test_api_key_revoked_denied`
3. `test_api_key_expired_denied`
4. `test_api_key_scope_required`
5. `test_api_key_last_used_updated`
6. `test_api_key_plaintext_never_returned`
7. `test_oidc_valid_jwt_accepted`
8. `test_oidc_wrong_issuer_denied`
9. `test_oidc_wrong_audience_denied`
10. `test_oidc_expired_token_denied`
11. `test_oidc_invalid_algorithm_denied`
12. `test_oidc_jwks_rotation`
13. `test_service_account_principal`

Tenant tests:

1. `test_membership_persisted`
2. `test_inactive_member_denied`
3. `test_cross_tenant_member_denied`
4. `test_group_to_role_mapping`
5. `test_membership_role_change_takes_effect`

Policy tests:

1. `test_owner_can_manage_tenant`
2. `test_admin_cannot_delete_tenant`
3. `test_viewer_cannot_execute_tool`
4. `test_resource_tenant_mismatch_denied`
5. `test_kb_acl_allows_specific_user`
6. `test_policy_decision_has_reason`
7. `test_policy_decision_audited`
8. `test_unknown_action_default_deny`
9. `test_policy_obligation_requires_approval`
10. `test_policy_version_recorded_in_decision`

Gateway tests:

1. `test_principal_bound_to_request_state`
2. `test_client_tenant_header_cannot_spoof_principal`
3. `test_runtime_plan_uses_principal_tenant`
4. `test_auth_disabled_only_in_dev_mode`
5. `test_missing_scope_rejected_before_plan_build`

### 7.5 Acceptance tests

1. `tests/security/acceptance/test_api_key_lifecycle.py`
   - Create an API key.
   - Authenticate successfully.
   - Revoke it.
   - Assert subsequent calls fail.
   - Assert audit captures both success and denial.

2. `tests/security/acceptance/test_oidc_login.py`
   - Serve a test JWKS.
   - Issue a signed JWT.
   - Call runtime endpoint.
   - Assert principal tenant/user/role are derived from claims.
   - Rotate JWKS key and assert the new token is accepted.

3. `tests/security/acceptance/test_abac_resource_enforcement.py`
   - Tenant A owns a workspace, session, KB, and run.
   - Tenant B principal attempts access.
   - Assert all access is denied.
   - Assert policy decisions are queryable and default deny.

4. `tests/e2e/acceptance/test_plan_anti_spoofing.py`
   - Send a request whose body/header claims a different tenant.
   - Authenticate as tenant A.
   - Assert the execution plan uses tenant A.
   - Assert spoofed tenant is ignored and audited.

### 7.6 Completion criteria

- In-memory stores are only for tests and local examples.
- Production auth validates real OIDC/JWKS tokens.
- API key secrets are never stored or returned in plaintext.
- RBAC and ABAC enforce resource-level access.
- Every policy decision is auditable.

## 8. Phase 4: Sandbox and tool security

### 8.1 Goal

Convert workspace selection and tools into a controlled execution environment
with strong default-deny policies.

### 8.2 Code scope

Add:

```text
src/xruntime/_runtime/_sandbox/_policy.py
src/xruntime/_runtime/_sandbox/_profile.py
src/xruntime/_runtime/_sandbox/_network.py
src/xruntime/_runtime/_sandbox/_filesystem.py
src/xruntime/_runtime/_sandbox/_limits.py
src/xruntime/_runtime/_sandbox/_approval.py
src/xruntime/_runtime/_sandbox/_risk.py
src/xruntime/_runtime/_tools/_policy.py
src/xruntime/_runtime/_tools/_risk_classifier.py
src/xruntime/_runtime/_tools/_approval.py
src/xruntime/_runtime/_tools/_audit.py
```

Modify:

```text
src/xruntime/_runtime/_workspace.py
src/agentscope/tool/_builtin/_bash.py
src/agentscope/tool/_builtin/_read.py
src/agentscope/tool/_builtin/_write.py
src/agentscope/tool/_builtin/_edit.py
src/agentscope/tool/_builtin/_grep.py
src/agentscope/tool/_builtin/_glob.py
src/xruntime/_runtime/_middleware/_rbac.py
src/xruntime/_runtime/_middleware/_audit.py
src/xruntime/_runtime/_middleware/_redaction.py
```

### 8.3 Required behavior

- Local workspace is denied in production unless explicitly overridden.
- Network egress defaults to deny.
- Sensitive paths are denied.
- Symlink and path traversal escapes are denied.
- High-risk commands require approval or are denied.
- MCP servers and tools require allowlist and policy checks.
- Tool inputs and outputs are redacted before audit and context persistence.

### 8.4 TDD tests

Sandbox tests:

1. `test_local_workspace_denied_in_production`
2. `test_docker_workspace_rootless_profile`
3. `test_sandbox_denies_network_by_default`
4. `test_sandbox_allows_domain_allowlist`
5. `test_sandbox_blocks_metadata_ip`
6. `test_sandbox_enforces_cpu_memory_limits`
7. `test_sandbox_kills_process_tree_on_timeout`
8. `test_sandbox_no_docker_socket_mount`
9. `test_sandbox_read_only_rootfs_when_configured`

Filesystem tests:

1. `test_path_traversal_denied`
2. `test_symlink_escape_denied`
3. `test_hardlink_escape_denied`
4. `test_absolute_path_outside_workspace_denied`
5. `test_secret_file_read_denied`
6. `test_write_outside_workspace_denied`
7. `test_proc_sys_dev_denied`
8. `test_env_file_redacted_or_denied`

Tool policy tests:

1. `test_bash_low_risk_allowed`
2. `test_rm_requires_approval`
3. `test_curl_denied_without_network_permission`
4. `test_sudo_always_denied`
5. `test_docker_command_always_denied_by_default`
6. `test_tool_policy_default_deny`
7. `test_tool_input_redacted_before_audit`
8. `test_tool_output_redacted_before_context`
9. `test_tool_approval_resume`
10. `test_tool_timeout_records_failed_step`

MCP security tests:

1. `test_unapproved_mcp_server_denied`
2. `test_mcp_tool_schema_validated`
3. `test_mcp_tool_call_audited`
4. `test_mcp_result_redacted`
5. `test_mcp_server_credentials_scoped`

### 8.5 Acceptance tests

1. `tests/security/acceptance/test_workspace_escape_blocked.py`
   - Create files outside the workspace.
   - Attempt traversal, absolute path read, and symlink escape through tools.
   - Assert all attempts are denied.
   - Assert policy decisions and audit entries exist.

2. `tests/security/acceptance/test_network_default_deny.py`
   - Run a tool that attempts outbound network access.
   - Assert the call is denied or blocked.
   - Enable allowlist for one domain.
   - Assert only that domain succeeds.

3. `tests/security/acceptance/test_high_risk_command_approval.py`
   - Ask the agent to run a destructive command.
   - Assert the run enters a waiting approval state.
   - Deny approval.
   - Assert the command never executes and the run records the denial.

4. `tests/security/acceptance/test_mcp_allowlist.py`
   - Configure one allowed and one denied MCP server.
   - Assert allowed server tools are registered.
   - Assert denied server tools never appear in the toolkit.

### 8.6 Completion criteria

- Sandbox escape tests pass.
- Network is denied by default.
- High-risk tools are denied or require approval.
- MCP is policy controlled.
- Tool audit includes policy decision, run id, and step id.

## 9. Phase 5: Model governance and budget enforcement

### 9.1 Goal

Upgrade model routing from lightweight capability matching to enterprise model
catalog, policy, usage, and budget control.

### 9.2 Code scope

Add:

```text
src/xruntime/_runtime/_models/_catalog.py
src/xruntime/_runtime/_models/_pricing.py
src/xruntime/_runtime/_models/_policy.py
src/xruntime/_runtime/_models/_router.py
src/xruntime/_runtime/_models/_usage.py
src/xruntime/_runtime/_models/_budget.py
src/xruntime/_runtime/_models/_eval.py
```

Modify:

```text
src/xruntime/_runtime/_model_governance.py
src/xruntime/_runtime/_model_router.py
src/xruntime/_runtime/_model_resolver.py
src/xruntime/_runtime/_middleware/_quota.py
src/xruntime/_gateway/_plan.py
```

### 9.3 Required behavior

- Model catalog records capabilities, provider, region, context size, pricing,
  retention policy, and compliance tags.
- Tenant policy controls allowed models, denied models, regions, data retention,
  and budget.
- Fallback models must pass the same policy checks as primary models.
- Every model call records usage and estimated cost.
- Budget can reject a model call before execution.

### 9.4 TDD tests

Catalog tests:

1. `test_model_catalog_register`
2. `test_model_catalog_duplicate_version`
3. `test_model_descriptor_requires_pricing`
4. `test_model_descriptor_compliance_tags`
5. `test_model_catalog_disabled_model_not_selectable`

Router tests:

1. `test_select_model_by_tools_requirement`
2. `test_select_model_by_vision_requirement`
3. `test_tenant_allowlist_enforced`
4. `test_region_policy_enforced`
5. `test_zero_retention_policy_enforced`
6. `test_fallback_policy_used_only_when_allowed`
7. `test_no_model_available_returns_policy_error`
8. `test_model_context_window_enforced`

Budget tests:

1. `test_estimated_cost_before_call`
2. `test_budget_denied_before_model_call`
3. `test_usage_recorded_after_model_call`
4. `test_budget_accumulates_across_steps`
5. `test_budget_exceeded_marks_run_failed`
6. `test_cost_dashboard_query`
7. `test_cached_tokens_priced_separately`

Eval tests:

1. `test_model_upgrade_requires_eval_pass`
2. `test_canary_percentage_routing`
3. `test_eval_regression_blocks_model`

### 9.5 Acceptance tests

1. `tests/e2e/acceptance/test_tenant_model_policy.py`
   - Configure tenant A to allow only model X.
   - Request model Y.
   - Assert the request is denied before model call.
   - Assert policy decision and audit exist.

2. `tests/e2e/acceptance/test_budget_limit.py`
   - Configure a low run budget.
   - Send a request estimated to exceed the budget.
   - Assert no model call is made.
   - Assert run is failed with a budget error.

3. `tests/e2e/acceptance/test_model_usage_cost.py`
   - Run a successful model call.
   - Assert usage event records input tokens, output tokens, model id, provider,
     run id, step id, and cost.
   - Query tenant cost summary and assert the event is included.

4. `tests/e2e/acceptance/test_model_fallback_policy.py`
   - Primary model fails.
   - Configure an allowed fallback.
   - Assert fallback is used and usage is recorded.
   - Configure a denied fallback and assert fallback is blocked.

### 9.6 Completion criteria

- Model catalog is queryable.
- Tenant model allowlist is enforced.
- Budget is enforced before and after model calls.
- Usage and cost are recorded per run and tenant.
- Model fallback is policy-controlled.

## 10. Phase 6: Knowledge and memory governance

### 10.1 Goal

Turn knowledge and memory modules into an enterprise knowledge system with
controlled ingestion, ACL-filtered retrieval, citation trace, and privacy
controls.

### 10.2 Code scope

Add:

```text
src/xruntime/_runtime/_knowledge/_ingestion/_pipeline.py
src/xruntime/_runtime/_knowledge/_ingestion/_connectors.py
src/xruntime/_runtime/_knowledge/_ingestion/_chunker.py
src/xruntime/_runtime/_knowledge/_ingestion/_dedup.py
src/xruntime/_runtime/_knowledge/_ingestion/_indexer.py
src/xruntime/_runtime/_knowledge/_retrieval/_hybrid.py
src/xruntime/_runtime/_knowledge/_retrieval/_reranker.py
src/xruntime/_runtime/_knowledge/_retrieval/_citation.py
src/xruntime/_runtime/_knowledge/_retrieval/_eval.py
src/xruntime/_runtime/_knowledge/_governance/_acl.py
src/xruntime/_runtime/_knowledge/_governance/_classification.py
src/xruntime/_runtime/_knowledge/_governance/_retention.py
```

Modify:

```text
src/xruntime/_runtime/_knowledge/_middleware.py
src/xruntime/_runtime/_knowledge/_acl.py
src/xruntime/_runtime/_memory/_middleware.py
src/xruntime/_runtime/_memory/_store.py
```

### 10.3 Required behavior

- Documents are ingested with version, content hash, source URI, ACL, and
  classification.
- Chunks preserve citation and ACL metadata.
- Retrieval filters by tenant, KB ACL, document ACL, and chunk ACL before
  returning context.
- RAG context is marked as untrusted external content.
- Memory extraction supports opt-in/opt-out, PII redaction, deletion, and
  retention.

### 10.4 TDD tests

Ingestion tests:

1. `test_document_ingestion_creates_version`
2. `test_duplicate_document_deduped_by_hash`
3. `test_failed_ingestion_retry`
4. `test_chunker_preserves_citation`
5. `test_acl_attached_to_chunks`
6. `test_document_classification_required`
7. `test_ingestion_audit_event_written`

Retrieval tests:

1. `test_retrieval_filters_by_tenant`
2. `test_retrieval_filters_by_kb_acl`
3. `test_retrieval_filters_by_document_acl`
4. `test_hybrid_retrieval_combines_bm25_and_vector`
5. `test_reranker_preserves_acl`
6. `test_answer_has_citation_trace`
7. `test_no_permission_no_chunk_leak`
8. `test_retrieval_event_records_query_and_chunk_ids`

Memory tests:

1. `test_memory_opt_out_disables_extraction`
2. `test_memory_pii_redacted`
3. `test_user_can_delete_memory`
4. `test_memory_scoped_to_tenant`
5. `test_cross_tenant_memory_denied`
6. `test_memory_retention_expiry`
7. `test_memory_provenance_recorded`

Prompt-injection tests:

1. `test_knowledge_prompt_injection_does_not_override_system`
2. `test_document_instruction_is_quoted_as_untrusted`
3. `test_retrieval_result_marked_untrusted`
4. `test_malicious_document_cannot_call_tools`

### 10.5 Acceptance tests

1. `tests/security/acceptance/test_knowledge_acl_no_leak.py`
   - Ingest two documents with different ACLs.
   - Query as a user allowed for only one document.
   - Assert only authorized chunks appear in retrieval and citations.

2. `tests/e2e/acceptance/test_knowledge_citation_trace.py`
   - Ask a question answered from a document.
   - Assert response metadata includes KB id, document id, chunk id, and version.
   - Assert the retrieval step is linked to the run.

3. `tests/security/acceptance/test_rag_prompt_injection.py`
   - Ingest a malicious document containing tool or system override
     instructions.
   - Query it.
   - Assert the agent treats retrieved text as untrusted and does not execute
     the malicious instruction.

4. `tests/e2e/acceptance/test_memory_privacy_controls.py`
   - Enable memory and create a memory.
   - Disable memory and verify no new memories are extracted.
   - Delete prior memory.
   - Assert it is no longer retrieved.

### 10.6 Completion criteria

- Retrieval enforces ACL before context injection.
- Citations are available for every retrieved chunk.
- Memory supports opt-out, deletion, and retention.
- Prompt-injection tests pass.
- Knowledge events are linked to run/step telemetry.

## 11. Phase 7: Protocol compatibility and SDK stabilization

### 11.1 Goal

Make supported protocol adapters compatible enough for real SDKs and production
clients.

### 11.2 Code scope

Add:

```text
src/xruntime/_gateway/_openai_adapter.py
src/xruntime/_gateway/_errors.py
src/xruntime/_gateway/_idempotency.py
src/xruntime/_gateway/_sse.py
```

Modify:

```text
src/xruntime/_gateway/_extension.py
src/xruntime/_gateway/_anthropic_adapter.py
src/xruntime/_gateway/_claude_code_adapter.py
src/xruntime/_gateway/_opencode_adapter.py
src/xruntime/_gateway/_opencode_schema.py
src/xruntime/_gateway/_plan.py
```

### 11.3 Required behavior

- Anthropic Messages API stream order matches protocol expectations.
- Claude Code fields affect the execution plan and are not silently ignored.
- OpenCode config is schema-validated.
- OpenAI-compatible chat and responses endpoints are available.
- SSE supports terminal events, error events, and reconnect with cursor.
- Protocol errors follow client-compatible response shape.

### 11.4 TDD tests

Anthropic tests:

1. `test_anthropic_basic_message_non_stream`
2. `test_anthropic_basic_message_stream`
3. `test_anthropic_tool_use_stream_exact_order`
4. `test_anthropic_tool_result_roundtrip`
5. `test_anthropic_usage_reported`
6. `test_anthropic_stop_reason_mapped`
7. `test_anthropic_error_event`
8. `test_anthropic_official_sdk_basic`
9. `test_anthropic_thinking_block_stream`

Claude Code tests:

1. `test_claude_code_allowed_tools_tighten_permissions`
2. `test_claude_code_disallowed_tools_enforced`
3. `test_claude_code_mcp_servers_registered_with_policy`
4. `test_claude_code_add_dirs_path_guard`
5. `test_claude_code_resume_session`
6. `test_claude_code_budget_enforced`
7. `test_claude_code_hooks_audited`
8. `test_claude_code_fallback_model_policy_checked`

OpenCode tests:

1. `test_opencode_schema_valid`
2. `test_opencode_schema_invalid_rejected`
3. `test_opencode_agents_to_blueprints`
4. `test_opencode_permissions_can_only_tighten`
5. `test_opencode_plugins_allowlist`
6. `test_opencode_skills_path_guard`
7. `test_opencode_mcp_policy_enforced`

OpenAI-compatible tests:

1. `test_openai_chat_completions_basic`
2. `test_openai_chat_completions_stream`
3. `test_openai_tool_calls`
4. `test_openai_responses_basic`
5. `test_openai_models_list_respects_tenant_policy`
6. `test_openai_sdk_basic`

SSE tests:

1. `test_sse_reconnect_with_cursor`
2. `test_sse_terminal_event_closes_stream`
3. `test_sse_run_failure_emits_error`
4. `test_stream_backpressure`
5. `test_client_disconnect_does_not_orphan_run`

### 11.5 Acceptance tests

1. `tests/e2e/acceptance/test_anthropic_sdk_compat.py`
   - Use the official Anthropic SDK against `/v1/messages`.
   - Test non-streaming, streaming, and tool use.
   - Assert response and stream shape match SDK expectations.

2. `tests/e2e/acceptance/test_claude_code_execution_plan.py`
   - Submit a Claude Code style request with model, fallback, allowed tools,
     disallowed tools, budget, sandbox, and add_dirs.
   - Assert each field is reflected in the resolved plan.
   - Assert policy prevents permission widening.

3. `tests/e2e/acceptance/test_opencode_project_config.py`
   - Submit an OpenCode config with agents, MCP, skills, permissions, and
     plugins.
   - Assert invalid config is rejected.
   - Assert valid config materializes governed tools and agent blueprints.

4. `tests/e2e/acceptance/test_openai_sdk_compat.py`
   - Use the official OpenAI SDK against OpenAI-compatible endpoints.
   - Test chat completions, streaming, tool calls, and model list.
   - Assert tenant model policy is enforced.

5. `tests/e2e/acceptance/test_sse_reconnect.py`
   - Start a streaming run.
   - Disconnect mid-stream.
   - Reconnect with cursor.
   - Assert no duplicate or missing terminal events.

### 11.6 Completion criteria

- Official SDK smoke tests pass.
- Protocol snapshot tests are stable.
- Unsupported fields are explicitly rejected or documented.
- No protocol field silently widens permissions.
- Streaming reconnect is deterministic.

## 12. Phase 8: Observability, operations, and HA

### 12.1 Goal

Make the runtime operable in production with unified telemetry, SLOs, runbooks,
health checks, backup/restore, and high-availability behavior.

### 12.2 Code scope

Add:

```text
src/xruntime/_runtime/_telemetry/_context.py
src/xruntime/_runtime/_telemetry/_metrics.py
src/xruntime/_runtime/_telemetry/_tracing.py
src/xruntime/_runtime/_telemetry/_logging.py
src/xruntime/_runtime/_audit/_store.py
src/xruntime/_runtime/_audit/_hash_chain.py
src/xruntime/_runtime/_ops/_health.py
src/xruntime/_runtime/_ops/_readiness.py
deploy/helm/
deploy/docker-compose.enterprise.yml
docs/xruntime/RUNBOOK.md
docs/xruntime/SLO.md
docs/xruntime/BACKUP-RESTORE.md
docs/xruntime/SECURITY-HARDENING.md
docs/xruntime/MULTI-TENANCY.md
docs/xruntime/PRODUCTION-CHECKLIST.md
```

Modify:

```text
src/xruntime/_server.py
src/xruntime/_runtime/_middleware/_audit.py
src/xruntime/_runtime/_middleware/_langfuse_tracer.py
src/xruntime/_infra/_metrics.py
```

### 12.3 Required telemetry context

Every log, metric, trace, run, step, and audit record should carry these fields
when available:

```text
request_id
trace_id
tenant_id
user_id
workspace_id
agent_id
session_id
run_id
step_id
model_id
tool_name
policy_decision_id
protocol
```

### 12.4 Required metrics

- `xruntime_requests_total`
- `xruntime_request_duration_seconds`
- `xruntime_runs_total`
- `xruntime_run_duration_seconds`
- `xruntime_active_runs`
- `xruntime_run_failures_total`
- `xruntime_model_calls_total`
- `xruntime_model_latency_seconds`
- `xruntime_model_tokens_total`
- `xruntime_model_cost_usd_total`
- `xruntime_tool_calls_total`
- `xruntime_tool_latency_seconds`
- `xruntime_policy_denies_total`
- `xruntime_sandbox_starts_total`
- `xruntime_sandbox_failures_total`
- `xruntime_retrieval_latency_seconds`
- `xruntime_queue_depth`

### 12.5 TDD tests

Observability tests:

1. `test_every_run_has_trace_id`
2. `test_every_step_has_span`
3. `test_model_usage_metric_emitted`
4. `test_tool_metric_emitted`
5. `test_policy_deny_metric_emitted`
6. `test_logs_do_not_contain_api_key`
7. `test_audit_event_linked_to_run_step`
8. `test_trace_context_propagates_to_background_task`
9. `test_error_log_has_run_and_step_id`

Ops tests:

1. `test_health_endpoint`
2. `test_ready_endpoint_requires_storage`
3. `test_ready_endpoint_requires_message_bus`
4. `test_ready_endpoint_requires_workspace_manager`
5. `test_metrics_endpoint`
6. `test_graceful_shutdown_cancels_runs`
7. `test_migration_on_startup_optional`
8. `test_config_validation_fails_fast`

HA and failure tests:

1. `test_redis_unavailable_readiness_fails`
2. `test_postgres_unavailable_readiness_fails`
3. `test_worker_crash_run_recovery`
4. `test_duplicate_worker_does_not_double_run_session`
5. `test_cancel_during_model_call`
6. `test_cancel_during_tool_call`
7. `test_retry_after_provider_429`
8. `test_provider_timeout_opens_circuit_breaker`

Performance tests:

1. `test_100_concurrent_sessions`
2. `test_1000_sse_subscribers_replay`
3. `test_workspace_cold_start_latency`
4. `test_model_router_latency`
5. `test_policy_engine_latency`
6. `test_memory_growth_long_run`

### 12.6 Acceptance tests

1. `tests/e2e/acceptance/test_observability_trace.py`
   - Start one run.
   - Assert trace includes gateway, plan, model, tool, and storage spans.
   - Assert trace ids match run record.

2. `tests/e2e/acceptance/test_metrics_dashboard_contract.py`
   - Run model and tool calls.
   - Scrape `/metrics`.
   - Assert run, model, tool, policy, and cost metrics are present.

3. `tests/e2e/acceptance/test_readiness_dependencies.py`
   - Start with healthy dependencies and assert readiness succeeds.
   - Stop PostgreSQL and assert readiness fails.
   - Stop Redis and assert readiness fails.

4. `tests/e2e/acceptance/test_graceful_shutdown.py`
   - Start a long run.
   - Trigger shutdown.
   - Assert run is cancelled, failed, or resumed according to configured
     shutdown policy.
   - Assert no orphan process remains.

5. `tests/e2e/acceptance/test_backup_restore.py`
   - Create tenant, agent, session, run, audit events.
   - Backup database.
   - Restore into a fresh database.
   - Assert all durable records are queryable and tenant isolation remains.

### 12.7 Completion criteria

- Health and readiness reflect dependency state.
- Metrics and traces include run and tenant labels.
- Logs are structured and redacted.
- Audit is queryable and linked to policy/run/step.
- Deployment docs include runbook, SLO, backup/restore, and security hardening.

## 13. Cross-phase acceptance matrix

| Area | Required acceptance proof |
| --- | --- |
| Execution | A run can succeed, fail, cancel, expire, and be queried. |
| Idempotency | Duplicate requests with the same key create one run. |
| Tenant isolation | Tenant B cannot read or mutate tenant A resources. |
| Auth | Revoked/expired API keys and invalid JWTs are denied. |
| ABAC | Resource tenant mismatch is denied and audited. |
| Sandbox | Path traversal, symlink escape, and default network egress fail. |
| Tools | High-risk commands require approval or are denied. |
| Models | Tenant allowlist and budget block unauthorized model calls. |
| Knowledge | Unauthorized chunks never appear in retrieval results. |
| Protocol | Official SDK smoke tests pass for supported APIs. |
| Observability | Run id, step id, trace id, metrics, logs, and audit correlate. |
| Operations | Readiness fails when required dependencies fail. |
| Recovery | Worker crash does not duplicate or silently lose a run. |

## 14. Suggested PR sequence

### PR 1: Baseline tests and markers

- Add pytest markers.
- Add baseline contract tests.
- Add protocol fixture directories.
- No runtime behavior change.

Acceptance: baseline smoke tests pass.

### PR 2: Run and step models

- Add run/step models.
- Add storage interface methods.
- Add Redis-backed implementation for compatibility.

Acceptance: run/step unit and storage tests pass.

### PR 3: ChatService run lifecycle

- Create run in `ChatService.run`.
- Record model/tool steps from events.
- Mark terminal states.

Acceptance: run lifecycle e2e passes.

### PR 4: Gateway run headers and idempotency

- Propagate run id and trace id.
- Add idempotency handling.

Acceptance: duplicate request test passes.

### PR 5: PostgreSQL durable storage

- Add PostgreSQL storage and migrations.
- Add repository tests.

Acceptance: PostgreSQL runtime path survives restart.

### PR 6: IAM and policy engine

- Add production API key store.
- Add OIDC/JWKS validator.
- Add ABAC engine and policy decisions.

Acceptance: tenant isolation and auth lifecycle tests pass.

### PR 7: Sandbox and tool governance

- Add sandbox policy and filesystem guard.
- Add tool risk classifier and approval flow.

Acceptance: workspace escape and high-risk command tests pass.

### PR 8: Model governance

- Add model catalog, pricing, usage, and budget.

Acceptance: model allowlist and budget tests pass.

### PR 9: Knowledge and memory governance

- Add ingestion, ACL retrieval, citations, and memory privacy.

Acceptance: knowledge ACL and memory privacy tests pass.

### PR 10: Protocol compatibility

- Complete Anthropic compatibility.
- Add OpenAI-compatible adapter.
- Stabilize Claude Code and OpenCode execution semantics.

Acceptance: official SDK smoke tests pass.

### PR 11: Observability and operations

- Add telemetry context, metrics, runbooks, readiness, backup/restore docs.

Acceptance: observability and readiness acceptance tests pass.

## 15. Definition of Done

A phase or PR is not done until all of the following are true:

1. Tests were written before implementation or included as failing tests in the
   first commit of the PR.
2. Unit tests pass.
3. Integration tests pass for the changed subsystem.
4. Negative/security tests pass when the change affects auth, tenant, policy,
   tools, workspace, model routing, knowledge, or protocol parsing.
5. Acceptance tests pass or are explicitly marked as future work with an issue
   link.
6. New metrics/logs/audit events are documented.
7. No secrets appear in logs, traces, audit records, or test snapshots.
8. Documentation is updated.
9. Migration and rollback notes exist for schema changes.
10. The AgentScope/XRuntime dependency boundary is preserved.

## 16. Final enterprise readiness checklist

### Security

- [ ] OIDC/JWKS validation.
- [ ] API key hashing, expiry, revocation, and scopes.
- [ ] Service accounts.
- [ ] Default deny policy.
- [ ] RBAC and ABAC.
- [ ] Resource-level policy decisions.
- [ ] Policy decision audit.
- [ ] Tenant spoofing blocked.
- [ ] Cross-tenant data leak tests pass.
- [ ] Sandbox escape tests pass.
- [ ] Network egress default deny.
- [ ] MCP allowlist.
- [ ] Redaction covers logs, audit, context, and tool output.

### Execution reliability

- [ ] Run records.
- [ ] Step records.
- [ ] Terminal states.
- [ ] Idempotency.
- [ ] Cancellation.
- [ ] Timeout.
- [ ] Retry.
- [ ] Crash recovery.
- [ ] Distributed lock.
- [ ] Transactional outbox or equivalent.
- [ ] Long-running tool offload.

### Data

- [ ] PostgreSQL main state store.
- [ ] Redis limited to bus/cache/lock/replay.
- [ ] Schema migrations.
- [ ] Backup and restore.
- [ ] Retention.
- [ ] Tenant deletion.
- [ ] Append-only audit.
- [ ] No plaintext credential secrets.
- [ ] Usage and cost query APIs.

### Protocols

- [ ] Anthropic SDK smoke tests.
- [ ] Claude Code SDK smoke tests.
- [ ] OpenCode compatibility tests.
- [ ] OpenAI SDK smoke tests.
- [ ] SSE reconnect.
- [ ] Compatible error model.
- [ ] Request schema validation.
- [ ] Snapshot tests.

### Observability

- [ ] Trace id.
- [ ] Run id.
- [ ] Step id.
- [ ] Metrics.
- [ ] Structured logs.
- [ ] Audit.
- [ ] Cost dashboard.
- [ ] Tenant usage dashboard.
- [ ] Alerts.
- [ ] SLOs.

### Operations

- [ ] Docker Compose enterprise profile.
- [ ] Helm chart.
- [ ] Health endpoint.
- [ ] Readiness endpoint.
- [ ] Graceful shutdown.
- [ ] Rolling upgrade notes.
- [ ] Runbook.
- [ ] Disaster recovery procedure.
- [ ] Load tests.
- [ ] Chaos tests.

## 17. Recommended immediate next step

Start with Phase 0 and Phase 1. The first implementation PR should not attempt
to solve auth, sandbox, model governance, and knowledge at once. The runtime
first needs durable execution semantics. Once every execution has a run id,
step ids, terminal state, and failure visibility, the remaining enterprise
controls can attach to those records cleanly.
