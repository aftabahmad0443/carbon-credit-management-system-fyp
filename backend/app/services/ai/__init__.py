"""AI integration layer: loads the trained model artifacts and runs inference.

Nothing else in the backend should import ``joblib``/``sklearn`` directly. The
routes call the service objects in this package, which in turn use
:mod:`app.services.ai.model_loader` to obtain the already-fitted scikit-learn
pipelines from ``app/ml_models``.

These artifacts are *pre-fitted* ``sklearn.pipeline.Pipeline`` objects exported
by ``ai/training/train_models.py``. They bundle their own preprocessing
(``ColumnTransformer`` with ``OneHotEncoder`` + ``StandardScaler``) as the first
step, so inference must feed a ``pandas.DataFrame`` with the original raw
columns - never a pre-encoded array.
"""

from app.services.ai.model_loader import (  # noqa: F401
    ModelLoader,
    ModelLoadError,
    ModelSpec,
    ModelNotLoaded,
    get_loader,
)

__all__ = [
    "ModelLoader",
    "ModelLoadError",
    "ModelSpec",
    "ModelNotLoaded",
    "get_loader",
]
