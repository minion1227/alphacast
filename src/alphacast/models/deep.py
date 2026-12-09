"""Deep-learning sequence learners: PyTorch LSTM and TensorFlow/Keras GRU.

Both consume a sliding window of the last ``window`` days of standardised
features and regress the h-day forward log return. With only ~2 years of daily
bars these networks are deliberately tiny and heavily regularised (dropout,
weight decay, early stopping on a time-ordered validation tail); the stack
decides how much weight they deserve.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from alphacast.models.learners import Learner, TrainRangeClipper, clip_to_train_targets, target

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")


def _windows(frame, train_idx, test_idx, features, horizon, window):
    """Return (X_train, y_train, X_test, y_scale) with scalers fit on train rows only."""
    X = frame[features].to_numpy(dtype=float)
    imp = SimpleImputer(strategy="median", keep_empty_features=True).fit(X[train_idx])
    clip = TrainRangeClipper().fit(imp.transform(X[train_idx]))
    sc = StandardScaler().fit(clip.transform(imp.transform(X[train_idx])))
    Z = np.nan_to_num(sc.transform(clip.transform(imp.transform(X))))
    y = frame[target(horizon)].to_numpy(dtype=float)

    tr = [i for i in train_idx if i >= window - 1 and not np.isnan(y[i])]
    y_scale = np.nanstd(y[tr]) or 1.0
    Xtr = np.stack([Z[i - window + 1 : i + 1] for i in tr]).astype(np.float32)
    ytr = (y[tr] / y_scale).astype(np.float32)
    Xte = np.stack([Z[max(0, i - window + 1) : i + 1] if i >= window - 1 else
                    np.vstack([np.zeros((window - 1 - i, Z.shape[1])), Z[: i + 1]]) for i in test_idx]).astype(np.float32)
    return Xtr, ytr, Xte, y_scale


@dataclass(eq=False)
class TorchLSTM(Learner):
    name: str = "lstm_torch"
    window: int = 20
    hidden: int = 16
    epochs: int = 80
    patience: int = 10
    lr: float = 1e-3
    seed: int = 42

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        import torch
        from torch import nn

        torch.manual_seed(self.seed)
        np.random.seed(self.seed)
        torch.set_num_threads(4)
        Xtr, ytr, Xte, ys = _windows(frame, train_idx, test_idx, features, horizon, self.window)
        n_val = max(20, int(0.15 * len(Xtr)))
        Xv, yv, Xt, yt = Xtr[-n_val:], ytr[-n_val:], Xtr[:-n_val], ytr[:-n_val]

        class Net(nn.Module):
            def __init__(self, n_in, hidden):
                super().__init__()
                self.lstm = nn.LSTM(n_in, hidden, batch_first=True)
                self.head = nn.Sequential(nn.Dropout(0.3), nn.Linear(hidden, 1))

            def forward(self, x):
                out, _ = self.lstm(x)
                return self.head(out[:, -1]).squeeze(-1)

        net = Net(Xtr.shape[2], self.hidden)
        opt = torch.optim.AdamW(net.parameters(), lr=self.lr, weight_decay=1e-2)
        loss_fn = nn.HuberLoss()
        Xt_t, yt_t = torch.from_numpy(Xt), torch.from_numpy(yt)
        Xv_t, yv_t = torch.from_numpy(Xv), torch.from_numpy(yv)
        best, best_state, bad = np.inf, None, 0
        for _ in range(self.epochs):
            net.train()
            perm = torch.randperm(len(Xt_t))
            for b in range(0, len(perm), 32):
                idx = perm[b : b + 32]
                opt.zero_grad()
                loss_fn(net(Xt_t[idx]), yt_t[idx]).backward()
                opt.step()
            net.eval()
            with torch.no_grad():
                v = loss_fn(net(Xv_t), yv_t).item()
            if v < best - 1e-5:
                best, bad = v, 0
                best_state = {k: t.clone() for k, t in net.state_dict().items()}
            else:
                bad += 1
                if bad >= self.patience:
                    break
        if best_state:
            net.load_state_dict(best_state)
        net.eval()
        with torch.no_grad():
            pred = net(torch.from_numpy(Xte)).numpy() * ys
        return clip_to_train_targets(pred, frame.loc[train_idx, target(horizon)])


@dataclass(eq=False)
class KerasGRU(Learner):
    name: str = "gru_keras"
    window: int = 20
    hidden: int = 16
    epochs: int = 80
    patience: int = 10
    seed: int = 42

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        import tensorflow as tf

        tf.keras.utils.set_random_seed(self.seed)
        Xtr, ytr, Xte, ys = _windows(frame, train_idx, test_idx, features, horizon, self.window)
        model = tf.keras.Sequential([
            tf.keras.layers.Input(shape=Xtr.shape[1:]),
            tf.keras.layers.GRU(self.hidden, kernel_regularizer=tf.keras.regularizers.l2(1e-3)),
            tf.keras.layers.Dropout(0.3),
            tf.keras.layers.Dense(1),
        ])
        model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss=tf.keras.losses.Huber())
        n_val = max(20, int(0.15 * len(Xtr)))
        model.fit(Xtr[:-n_val], ytr[:-n_val], validation_data=(Xtr[-n_val:], ytr[-n_val:]),
                  epochs=self.epochs, batch_size=32, verbose=0, shuffle=True,
                  callbacks=[tf.keras.callbacks.EarlyStopping(patience=self.patience, restore_best_weights=True)])
        pred = model.predict(Xte, verbose=0).ravel() * ys
        tf.keras.backend.clear_session()
        return clip_to_train_targets(pred, frame.loc[train_idx, target(horizon)])
