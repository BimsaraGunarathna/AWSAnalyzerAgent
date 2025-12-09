<!--
Sync Impact Report
==================
Version change: 0.0.0 → 1.0.0 (MAJOR - initial ratification)
Modified principles: N/A (initial creation)
Added sections: All (6 Core Principles, Tech Stack Mandate, Governance)
Removed sections: N/A
Templates requiring updates:
  - .specify/templates/plan-template.md: ✅ No changes needed (Constitution Check section is generic)
  - .specify/templates/spec-template.md: ✅ No changes needed
  - .specify/templates/tasks-template.md: ✅ No changes needed
Follow-up TODOs: None
-->

# CloudSentinel Constitution

## Core Principles

### I. Security First (Read-Only Zero Trust)

The application MUST NEVER use long-lived Admin keys or store permanent AWS credentials with write access.

**Non-Negotiable Rules:**
- The system MUST operate using a single IAM User (in the Root/Management account) with ONLY `sts:AssumeRole` permissions
- The system MUST assume specific cross-account roles (`KestraAuditorRole`) to read data from member accounts
- All assumed roles MUST be read-only with no resource modification capabilities
- Credentials MUST be short-lived (STS tokens) and automatically rotated
- No AWS credentials with administrative privileges are permitted anywhere in the stack

**Rationale:** Zero-trust security posture ensures that even if the system is compromised, attackers cannot modify AWS resources or escalate privileges across accounts.

### II. Single-File Deployment

The entire application stack MUST be deployable from a single `docker-compose.yml` file.

**Non-Negotiable Rules:**
- All services (Orchestrator, Database, AI Proxy, UI) MUST be defined in one `docker-compose.yml`
- No external infrastructure dependencies beyond what is declared in the compose file
- The stack MUST be reproducible: `docker compose up` on a fresh machine MUST yield a working system
- All service configurations MUST be passed via environment variables or mounted config files

**Rationale:** On-premise deployment simplicity is paramount. Operations teams MUST be able to deploy, backup, and restore the entire system without cloud-specific tooling or complex orchestration.

### III. Cost Guardrails

All LLM/AI API calls MUST be routed through a self-hosted proxy with enforced budget limits.

**Non-Negotiable Rules:**
- Direct API calls to LLM providers (OpenAI, Anthropic, etc.) are FORBIDDEN from application code
- All AI requests MUST pass through the LiteLLM proxy container
- Hard budget caps ($50/month default) MUST be enforced at the proxy level
- Budget exhaustion MUST fail gracefully (no silent degradation, no bypassing)
- Spend tracking and alerts MUST be visible in the proxy dashboard

**Rationale:** Uncontrolled AI API costs can quickly exceed infrastructure budgets. Centralized proxy control provides cost visibility, rate limiting, and the ability to switch providers without code changes.

### IV. Configuration as Code

All system logic and infrastructure MUST be defined in version-controlled configuration files.

**Non-Negotiable Rules:**
- Workflow orchestration logic MUST be defined in YAML (Kestra flows)
- Infrastructure provisioning (AWS roles, policies) MUST be defined in Terraform
- No "ClickOps" - manual console configurations are FORBIDDEN for production systems
- All configuration changes MUST go through version control (Git)
- Environment-specific values MUST use variables, not hardcoded values

**Rationale:** Reproducibility, auditability, and disaster recovery require that the entire system state be reconstructible from code. Manual configurations create drift and undocumented dependencies.

### V. Tech Stack Mandate

The following technology choices are MANDATORY and MUST NOT be substituted without constitution amendment.

**Non-Negotiable Stack:**
- **Orchestrator:** Kestra (workflow automation and scheduling)
- **AI Proxy:** LiteLLM (model routing, cost control, provider abstraction)
- **UI/RAG:** Open WebUI (chat interface, document interaction)
- **Database:** PostgreSQL (shared instance for Kestra state AND business/FinOps data)

**Rationale:** A fixed stack ensures team expertise accumulates, documentation remains relevant, and integration patterns are well-understood. Fragmentation across tools creates maintenance burden and knowledge silos.

### VI. Model Agnosticism & Data Sovereignty

Raw data MUST be persisted locally before any AI processing, ensuring complete independence from AI providers.

**Non-Negotiable Rules:**
- **Raw Data First:** The system MUST store raw AWS metrics (JSON responses) in PostgreSQL BEFORE sending data to any AI model
- **Decoupled Intelligence:** The AI layer is a "View" or "Processor" - replacing the AI model MUST NOT result in data loss
- The system MUST support regenerating reports from historical database data using different model prompts or providers
- No AI-generated summaries or interpretations may be stored as the sole record of truth
- Historical analysis MUST be possible without AI availability

**Rationale:** AI providers change pricing, capabilities, and availability. Business data is the organization's asset; AI analysis is a commodity service. Decoupling ensures long-term data sovereignty and vendor independence.

## Tech Stack Compliance

### Approved Components

| Layer | Component | Version Policy | Substitution Allowed |
|-------|-----------|----------------|---------------------|
| Orchestration | Kestra | Latest stable | NO |
| AI Gateway | LiteLLM | Latest stable | NO |
| Chat/RAG UI | Open WebUI | Latest stable | NO |
| Database | PostgreSQL | 15+ | NO |
| Container Runtime | Docker/Podman | Latest stable | YES (compatible runtimes) |

### Forbidden Patterns

- Cloud-managed workflow services (AWS Step Functions, Azure Logic Apps)
- Direct LLM API calls without proxy mediation
- External SaaS databases (RDS, Cloud SQL) for business data
- Manual AWS console operations for production configuration

## Governance

### Amendment Process

1. **Proposal:** Submit written amendment with rationale and impact analysis
2. **Review Period:** Minimum 48 hours for team review
3. **Approval:** Requires explicit sign-off from project lead
4. **Migration Plan:** Breaking changes require documented migration path
5. **Version Bump:** Update constitution version per semantic versioning rules

### Compliance Verification

- All pull requests MUST include a Constitution Check confirming principle adherence
- Code reviews MUST verify no forbidden patterns are introduced
- Automated checks SHOULD enforce tech stack compliance where possible
- Quarterly audits SHOULD review system state against constitution

### Versioning Policy

- **MAJOR:** Principle removal, redefinition, or backward-incompatible governance changes
- **MINOR:** New principle added, material guidance expansion
- **PATCH:** Clarifications, wording improvements, non-semantic refinements

**Version**: 1.0.0 | **Ratified**: 2025-12-09 | **Last Amended**: 2025-12-09
