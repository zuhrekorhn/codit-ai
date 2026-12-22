"""exclude_model_id parametresi. Özet ve liste aynısını kullanır (contracts/openapi/usage.yaml)."""

import uuid
from typing import Annotated

from fastapi import Query

ExcludedModels = Annotated[list[uuid.UUID], Query(alias="exclude_model_id", max_length=100)]
