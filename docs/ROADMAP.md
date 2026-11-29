# Roadmap

The first release is a finished comparison of a bounded, explicit model. Long-term work should help researchers and procurement teams reproduce a defensible scenario, not multiply repositories or activity counts.

1. **A sourced, boundary-comparable case study.** Select one equivalent service and geography, verify source licenses and factor definitions, retain factor provenance and uncertainty, and reproduce an independently worked comparison. Keep the hypothetical example for tests.
2. **Additional declared sensitivity dimensions — washing grid implemented in 0.3.0.** The [bounded washing grid](WASH_SENSITIVITY.md) preserves separate source inputs/provenance and shows explicit changes from the base reusable case at each lifespan. Its hypothetical worked example is independently checked. Future dimensions still need compatible boundaries and justified operational assumptions; varied assumptions are not observed causal effects.
3. **A report suitable for review — implemented in 0.2.0.** The [plain-text review format](REPORTS.md) presents the scenario table, exact quantities, units, assumptions, version, source hash and recoverable original input. It uses the same calculation as the default JSON format. A future CSV export still needs a separate spreadsheet-safety contract; plain-text literal escaping is not a spreadsheet sanitizer.
4. **Operational realism as a separate model version.** Investigate fleet sizing, wash turnaround, loss and return processes from explicit evidence. Specify the functional unit and replacement process before implementing them; do not retrofit a dynamic return rate into the current ceiling formula.

Every contribution should deliver one useful outcome, explain its assumptions and limits, pass relevant checks, and receive actual independent review. Never fabricate factors, authorship or review activity. The project does not promise a persistent crossover threshold, comprehensive environmental ranking or certified LCA.
