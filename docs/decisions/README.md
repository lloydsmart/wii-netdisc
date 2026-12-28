# Architecture decision records

Use numbered records for decisions with lasting consequences. Each record should
state status, date, context, decision, alternatives, evidence and consequences.

Statuses are **Proposed**, **Accepted**, **Rejected** or **Superseded**. Preserve old
records and link to replacements; never silently rewrite a historical decision.
Acceptance records an explicit owner decision, not an agent's confidence.

| Record | Status | Subject |
| --- | --- | --- |
| [0001](0001-research-first.md) | Accepted | Research scope and evidence gate |
| [0002](0002-repository-workflow.md) | Accepted | GPL-3.0-only and develop/main workflow |
| [0003](0003-stock-dip-build-strategy.md) | Accepted | Make interface and PC-only stock DIP measurement |
| [0004](0004-pc-only-fixture-simulation.md) | Accepted | Deterministic PC-only diagnostic fixture simulation |
| [0005](0005-experimental-dip-sizing-link.md) | Accepted | PC-only sizing of one complete experimental direct-DIP TCP probe |
| [0006](0006-dip-adapter-sizing-link.md) | Accepted | PC-only sizing of the DIP adapter common to the separate-service candidates |
| [0007](0007-minimal-dip-selector-sizing-link.md) | Accepted | PC-only sizing of a minimal explicit WBFS device selector in DIP |
| [0008](0008-legacy-frag-caller-contract.md) | Accepted | Local FRAG indirect-buffer contract for the ADR 0007 selector |
| [0009](0009-ambiguous-local-restoration.md) | Accepted | Refuse ambiguous local restoration while preserving the saved local tuple |
| [0010](0010-selector-footprint-attribution.md) | Accepted | Check historical archive identity and map-level placement separately, then attribute stock and attempted selector executable spans |
| [0011](0011-attribution-failure-diagnostics.md) | Accepted | Five fixed workflow-log diagnostics for whole-file attribution failure |
| [0012](0012-private-attribution-diagnostics.md) | Accepted | One separately approved private local attribution build and repeated read-only inspection of its retained evidence |
| [0013](0013-dip-rebalance-sizing.md) | Accepted | One local matched sizing experiment with a one-page DIP rebalance on the complete selector |
| [0014](0014-stock-dipp-ehci-network-backend.md) | Accepted | Test stock DIPP with a read-only NBD provider on USB WFS and size the complete replacement against stock EHCI pages |
| [0015](0015-experiment-a-nbdkit-pin.md) | Accepted | Use upstream nbdkit 1.48.1 for the next stock-DIPP interoperability experiment |
| [0016](0016-b005-target-qualification.md) | Accepted | Staged diagnostic qualification of measured B-005 on one original Wii |
| [0017](0017-strategic-pause.md) | Accepted | Retain Wii NetDisc as dormant research pending evidence from RiftWii |

Technical architecture is still proposed. Create a new ADR when the feasibility
research can support a concrete decision.
