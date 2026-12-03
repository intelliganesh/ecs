# ESC agent entrypoint

Read [AGENTS.md](AGENTS.md) for repository-wide boundaries, then [README.md](README.md) and the relevant guide in [docs](docs/ARCHITECTURE.md).

The shared workflow skills live in `skills/*/SKILL.md`. `.claude/skills` and `.agents/skills` point to that same directory. Skills support authorized work; they do not grant database, Save, Run, scheduler or mail permissions.

Preserve the existing working tree. For analysis use read-only inspection. Do not execute `server.sh`, migrations, report procedures or job APIs merely to inspect the project. Keep credentials and payroll values out of output. SQL, SP and live-data changes require explicit task authorization. Keep local QA mail disabled. Follow the job 60 guide only for an explicitly authorized job 60 test.

Use [TESTING.md](docs/TESTING.md) to distinguish mocked checks from live validation. Update documentation when a requested implementation changes the documented contract.

## Keep documentation aligned with changes

For every future requested change, check whether it changes the documented UI,
API/payload, validation, business rules, tables/queries/SP contract, configuration,
scheduling, exports, security, deployment, testing or workflow. Update the affected
README, focused `docs/*.md`, CHANGELOG and/or `skills/*/SKILL.md` in the same task
when necessary. Update AGENTS.md or CLAUDE.md when contributor instructions change.
Do not edit every document for an unrelated change or turn historical QA reports
into claims of newly executed tests. Record source evidence and verification limits;
never document planned behavior as implemented. Documentation maintenance does not
authorize application/DB changes, service startup, live Save/Run or mail delivery.
