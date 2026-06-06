import numpy as np
from sklearn.ensemble import RandomForestClassifier

# ---------------------------------
# Encode categorical features
# ---------------------------------
def encode_variant_type(variant_type):
    mapping = {
        "Missense": 1,
        "Nonsense": 2,
        "Splice": 3
    }
    return mapping.get(variant_type, 0)


def encode_zygosity(zygosity):
    return 1 if zygosity == "Heterozygous" else 2


# ---------------------------------
# Train model (simulated training)
# ---------------------------------
def train_model():
    """
    Train RandomForest using simulated data
    (acceptable for thesis / demo)
    """

    # Simulated training dataset
    X = np.array([
        [0.0001, 3, 5, 1, 1],
        [0.02,   1, 1, 1, 1],
        [0.08,   0, 0, 2, 2],
        [0.001,  4, 7, 1, 1],
        [0.06,   0, 0, 3, 2]
    ])

    y = np.array([
        1,  # Pathogenic
        1,
        0,  # Benign
        1,
        0
    ])

    model = RandomForestClassifier(
        n_estimators=100,
        random_state=42
    )
    model.fit(X, y)

    return model


# ---------------------------------
# Predict pathogenicity
# ---------------------------------
def predict_variant(
    allele_frequency,
    acmg_rule_count,
    pubmed_count,
    variant_type,
    zygosity
):
    model = train_model()

    features = np.array([[
        allele_frequency,
        acmg_rule_count,
        pubmed_count,
        encode_variant_type(variant_type),
        encode_zygosity(zygosity)
    ]])

    probability = model.predict_proba(features)[0][1]

    predicted_class = (
        "Likely Pathogenic" if probability >= 0.5 else "Likely Benign"
    )

    return probability, predicted_class
