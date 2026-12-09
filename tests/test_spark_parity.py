"""PySpark feature port must match the pandas reference implementation."""

import shutil

import numpy as np
import pytest

from alphacast.features import engineering as fe
from tests.conftest import synthetic_chain

pytestmark = pytest.mark.skipif(shutil.which("java") is None, reason="PySpark needs a Java runtime")


def test_spark_matches_pandas():
    from alphacast.features.spark_features import PARITY_COLUMNS, make_features, spark_session

    daily = fe.daily_frame(fe.intraday_frame(synthetic_chain(120), None))
    expected = fe.make_features(daily)
    spark = spark_session("alphacast-test")
    cols = ["date", "open", "high", "low", "close", "tao_in", "volume_tao", "net_tao_flow",
            "tao_emission_day", "tao_emission_per_block"]
    got = make_features(spark.createDataFrame(daily[cols])).toPandas().sort_values("date").reset_index(drop=True)
    for c in PARITY_COLUMNS:
        np.testing.assert_allclose(got[c].astype(float), expected[c].astype(float), rtol=1e-9, atol=1e-12,
                                   equal_nan=True, err_msg=c)
