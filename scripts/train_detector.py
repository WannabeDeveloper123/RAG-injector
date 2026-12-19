import sys
from pathlib import Path

# so we can import guardian
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import joblib

from guardian.config import model_path
from guardian.detector import train_model
from guardian.training_data import generate

texts, labels = generate()
model = train_model(texts, labels)
model_path.parent.mkdir(exist_ok=True)
joblib.dump(model, model_path)
print("saved model trained on", len(texts), "examples to", model_path)
