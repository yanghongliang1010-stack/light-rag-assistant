# Real data safety routing

## Before reading data

- Confirm the source, owner, allowed purpose and whether cloud processing is permitted.
- Work from a copy under the private `incoming/` directory; preserve the original.
- List filenames, sizes, formats and column names before reading rows when that is enough for the current task.
- Do not expose sample values in commentary or tool output unless they are already synthetic or safely anonymized.

## During profiling

- Prefer counts, null rates, type summaries and bounded category counts.
- Do not print entire rows containing customer or order details.
- Detect and remove unnecessary names, phone numbers, addresses, IDs, tokens and free-text notes.
- Quarantine ambiguous files instead of silently coercing or dropping data.
- Record all transformations so results can be reproduced.

## During development and testing

- Derive a small synthetic fixture from the schema, not by copying real rows and changing one field.
- Keep real-data paths configurable outside the repository.
- Do not let automated tests access the private-data root.
- Do not add raw questions or model responses from the pilot to ordinary logs.

## Before cloud calls

Stop and obtain explicit confirmation for the exact provider, data fields, purpose and expected cost. If approval is absent, use local retrieval and synthetic data.

## Before export, backup or deletion

- Resolve the exact path and contents.
- Confirm encryption/access and retention.
- Avoid overwriting the only copy.
- Treat processed data and model-derived exports as private unless explicitly cleared.
- Report what was moved or deleted and whether recovery is possible.
