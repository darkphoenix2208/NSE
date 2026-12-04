"""Optional two-state Gaussian return model using forward filtering only."""
from __future__ import annotations

import numpy as np
from scipy.special import ndtr


def estimates(frame, train):
    from hmmlearn.hmm import GaussianHMM

    raw = frame.return_lag_0.to_numpy() * 100
    sample = raw[train]
    sample = sample[np.isfinite(sample)].reshape(-1, 1)
    if sample.std() < 1e-8:
        return np.full(len(raw), .5)
    model = GaussianHMM(2, covariance_type="diag", n_iter=60, random_state=50).fit(sample)
    means = model.means_[:, 0]
    std = np.sqrt(np.maximum(model.covars_.reshape(-1), 1e-8))
    posterior = model.startprob_
    probability_up = ndtr(means/std)
    probabilities = []
    for observation in raw:
        if np.isfinite(observation):
            log_density = -.5*((observation-means)/std)**2 - np.log(std)
            weights = posterior*np.exp(log_density-log_density.max())
            if weights.sum() > 0:
                posterior = weights/weights.sum()
        posterior = posterior @ model.transmat_
        probabilities.append(float(posterior @ probability_up))
    return np.clip(probabilities, 0, 1)
