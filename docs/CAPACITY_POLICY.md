# AKC logical capacity policy

The planned logical data budget is 1,000,000,000 bytes, split as requested:

| Partition | Budget | Share | Mutation policy |
|---|---:|---:|---|
| FOUNDATION | 300,000,000 bytes (300 MB) | 30% | Protected; bootstrap-only changes |
| GROWTH | 700,000,000 bytes (700 MB) | 70% | Append/revise under server policy |

Migration 014 stores these budgets in `partition_capacity_policy` and exposes:

- `partition_logical_usage`: estimated row storage across canonical entities, facts, relationships, timeline events, memories, personality traits, style examples, knowledge sources and chunks.
- `partition_capacity_status`: used bytes, remaining bytes, percentage, warning state and whether a hard limit is enabled.

## Important accounting boundary

This is a logical row-data estimate, not a disk quota. PostgreSQL indexes, WAL, free space, backups, container layers, external object storage and derived retrieval projections are not included. The current policy warns at 80% but does not reject writes. Hard enforcement stays disabled until actual workload and TOAST/index overhead are measured; enabling a hard limit prematurely could block memory writes unexpectedly.

Do not fill the budget artificially. Store only sourced or explicitly approved data. The 300/700 MB split is an allocation ceiling, not a target to consume.
