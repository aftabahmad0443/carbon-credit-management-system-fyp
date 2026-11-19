"""Context-aware, schema-driven demo data generation for the FYP.

Public entry points:

* :func:`scripts.seed.generator.SeedEngine` - the generator.
* :func:`scripts.seed.schema.inspect` - Source A (real database schema).
* :func:`scripts.seed.contracts.model_contracts` - Source C (trained-model
  feature contracts, read from the live artifacts).
"""

__all__ = ["schema", "contracts", "profiles", "config", "generator"]
