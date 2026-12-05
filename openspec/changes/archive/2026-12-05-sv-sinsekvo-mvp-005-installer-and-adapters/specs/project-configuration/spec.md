# Spec Delta

## ADDED Requirements

### Requirement: Codex model mapping
The configuration SHALL accept an optional `codex.models` mapping from the stage names `explore`, `propose`, `apply`, `verify` and `archive` to an entry with a `model` and an `effort`. Both members are required in every entry, are non-empty identifiers without whitespace, and the effort is passed to Codex unchanged because Codex's levels depend on the model. The bundled defaults define no entry, and an omitted `codex` section resolves to no mapping.

#### Scenario: Complete mapping
- **WHEN** `codex.models` holds an entry with `model` and `effort` for each of the five stages
- **THEN** the configuration loads and exposes those five entries

#### Scenario: Default configuration
- **WHEN** the bundled default configuration is resolved
- **THEN** it holds no Codex mapping, and the default template is unchanged

#### Scenario: Entry without effort
- **WHEN** `codex.models.apply` holds a `model` and no `effort`
- **THEN** loading fails with exit code 2 and names `codex.models.apply.effort`

#### Scenario: Unknown stage
- **WHEN** `codex.models` holds a key other than the five stage names
- **THEN** loading fails with exit code 2 and names the key

#### Scenario: Mapping does not affect Claude routing
- **WHEN** `codex.models` is complete and the provider is `claude-code`
- **THEN** every stage resolves from `openspec.models` and `verification` as before

## MODIFIED Requirements

### Requirement: Codex requires explicit models
When the provider is `codex`, every stage SHALL resolve its model and effort from its entry in `codex.models`, and that model MUST NOT be a Claude alias or an identifier that starts with `claude-`. `openspec.models`, `verification` and the bundled defaults MUST NOT be applied to Codex stages.

#### Scenario: Codex with default models
- **WHEN** the provider is `codex` and `codex.models` is omitted, incomplete or names a Claude alias for a stage
- **THEN** stage resolution reports missing Codex model mappings with the code `routing.codex_models_missing` and names every affected stage

#### Scenario: Codex with explicit models
- **WHEN** the provider is `codex` and `codex.models` holds an entry with a non-Claude model for every stage, including verification
- **THEN** stage resolution succeeds with those models and efforts

#### Scenario: Explicit OpenSpec stage models are not a mapping
- **WHEN** the provider is `codex`, `openspec.models` and `verification.model` are set explicitly to non-Claude identifiers, and `codex.models` is omitted
- **THEN** stage resolution reports missing Codex model mappings for all five stages
