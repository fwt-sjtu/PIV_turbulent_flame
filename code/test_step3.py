import unittest
import numpy as np
from piv_postprocess import validate_vectors
from piv_results import summarize_fields


class TestPostprocess(unittest.TestCase):
    def test_intermittent_motion(self):
        # Five whole-field bursts in 50 pairs must survive and contribute to RMS.
        x = np.zeros((50, 5, 5))
        x[::10] = 10
        d = validate_vectors(dict(dx_px=x, dy_px=-x, valid_piv=np.ones_like(x, bool),
            peak_ratio=np.full_like(x, 2.), x_px=np.arange(5), y_px=np.arange(5),
            pair_ids=np.arange(50)))
        np.testing.assert_array_equal(d["valid_final"], d["valid_nmt"])
        self.assertTrue(d["valid_final"].all())
        fields, _ = summarize_fields(d, .012, (0, 0, 5, 5))
        np.testing.assert_allclose(fields["Urms"], .3)
        np.testing.assert_allclose(fields["k"], .09)
        d["valid_final"][0,0,0] = False
        with self.assertRaises(ValueError):
            summarize_fields(d, .012, (0, 0, 5, 5))

    def test_missing_and_collinear(self):
        a = np.zeros((3, 5, 5))
        valid = a.astype(bool)
        valid[1, 2] = True
        valid[2] = True
        ratio = a + 2
        ratio[2, 2, 2] = np.inf
        data = validate_vectors(dict(dx_px=a+1, dy_px=a-1, peak_ratio=ratio, valid_piv=valid,
                                     pair_ids=np.arange(3), x_px=np.arange(5), y_px=np.arange(5)))
        self.assertFalse(data["is_filled"][0].any())
        self.assertTrue(np.isnan(data["dx_smooth_px"][0]).all())
        self.assertEqual(data["is_nearest"][1].sum(), 20)
        self.assertTrue(data["is_filled"][2, 2, 2])
        self.assertFalse(data["is_nearest"][2, 2, 2])
        np.testing.assert_array_equal(valid[2], True)
        self.assertFalse(np.any(data["valid_final"] & data["is_filled"]))
        before = summarize_fields(data, .012, (0,0,5,5))[0]
        for key in ("dx_filled_px","dy_filled_px","dx_smooth_px","dy_smooth_px"):
            data[key][:] = 1e6
        after = summarize_fields(data, .012, (0,0,5,5))[0]
        for k in ("U","V","Urms","Vrms","valid_count","k","I"):
            np.testing.assert_array_equal(before[k], after[k])


if __name__ == "__main__":
    unittest.main()
