import json
import tempfile
from pathlib import Path

import anndata as ad
import geopandas as gpd
import numpy as np
import pandas as pd
import spatialdata as sd
from pandas.testing import assert_frame_equal
from shapely.geometry import Point
from spatialdata.models import (
    Image2DModel,
    Labels2DModel,
    PointsModel,
    ShapesModel,
    TableModel,
    get_axes_names,
)
from spatialdata.transformations import Identity, Scale, Translation, get_transformation

## VIASH START
meta = {
    "temp_dir": tempfile.gettempdir(),
}
## VIASH END

print(f"Using spatialdata version: {sd.__version__}", flush=True)

rng = np.random.default_rng(0)

# One element of each kind, each with its own transformation to "global" so we
# can check that they survive the round trip.
image_values = rng.integers(0, 255, size=(3, 64, 64), dtype=np.uint8)
image_transform = Scale([2.0, 2.0], axes=("y", "x"))
image = Image2DModel.parse(
    image_values,
    dims=("c", "y", "x"),
    c_coords=["r", "g", "b"],
    transformations={"global": image_transform},
)

labels_values = np.zeros((64, 64), dtype=np.int32)
labels_values[10:20, 10:20] = 1
labels_values[30:45, 35:50] = 2
labels_transform = Translation([5.0, -3.0], axes=("x", "y"))
labels = Labels2DModel.parse(
    labels_values,
    dims=("y", "x"),
    transformations={"global": labels_transform},
)

points_df = pd.DataFrame(
    {
        "x": rng.uniform(0, 64, size=20),
        "y": rng.uniform(0, 64, size=20),
        "gene": pd.Categorical(rng.choice(["A", "B", "C"], size=20)),
    }
)
points = PointsModel.parse(
    points_df,
    coordinates={"x": "x", "y": "y"},
    feature_key="gene",
    transformations={"global": Identity()},
)

n_cells = 5
shapes_gdf = gpd.GeoDataFrame(
    {
        "geometry": [Point(x, y) for x, y in rng.uniform(0, 64, size=(n_cells, 2))],
        "radius": rng.uniform(1, 3, size=n_cells),
    },
    index=pd.Index([f"cell_{i}" for i in range(n_cells)]),
)
shapes_transform = Scale([0.5, 0.5], axes=("x", "y"))
shapes = ShapesModel.parse(shapes_gdf, transformations={"global": shapes_transform})

# A table that annotates the shapes, one row per circle.
table_adata = ad.AnnData(
    X=rng.poisson(2.0, size=(n_cells, 4)).astype(np.float32),
    obs=pd.DataFrame(
        {
            "region": pd.Categorical(["shapes"] * n_cells),
            "instance_id": shapes_gdf.index.to_numpy(),
            "cell_type": pd.Categorical(rng.choice(["T", "B"], size=n_cells)),
        },
        index=[f"obs_{i}" for i in range(n_cells)],
    ),
    var=pd.DataFrame(index=[f"gene_{i}" for i in range(4)]),
)
table = TableModel.parse(
    table_adata, region="shapes", region_key="region", instance_key="instance_id"
)

sdata = sd.SpatialData(
    images={"image": image},
    labels={"labels": labels},
    points={"points": points},
    shapes={"shapes": shapes},
    tables={"table": table},
)
print(sdata, flush=True)

zarr_path = Path(meta["temp_dir"]) / "test_spatialdata.zarr"
sdata.write(zarr_path)

# The whole store should be zarr v3: a zarr.json in every group and array, and
# none of the v2 metadata files.
root_meta = json.loads((zarr_path / "zarr.json").read_text())
assert root_meta["zarr_format"] == 3, f"Expected zarr v3, got {root_meta['zarr_format']}"
v2_files = [
    str(p.relative_to(zarr_path))
    for name in [".zgroup", ".zarray", ".zattrs"]
    for p in zarr_path.rglob(name)
]
assert not v2_files, f"Found zarr v2 metadata files: {v2_files}"
for element in ["images/image", "labels/labels", "points/points", "shapes/shapes", "tables/table"]:
    element_meta = json.loads((zarr_path / element / "zarr.json").read_text())
    assert element_meta["zarr_format"] == 3, f"{element} is not zarr v3"

sdata2 = sd.read_zarr(zarr_path)
print(sdata2, flush=True)

assert set(sdata2.images) == {"image"}
assert set(sdata2.labels) == {"labels"}
assert set(sdata2.points) == {"points"}
assert set(sdata2.shapes) == {"shapes"}
assert set(sdata2.tables) == {"table"}


# A transformation read back from disk can be spelled differently (a 2D scale
# on an image comes back with the channel axis added), so compare what it does,
# not how it is written down.
def check_transform(element, expected, name):
    actual = get_transformation(element, to_coordinate_system="global")
    axes = get_axes_names(element)
    actual_matrix = actual.to_affine_matrix(input_axes=axes, output_axes=axes)
    expected_matrix = expected.to_affine_matrix(input_axes=axes, output_axes=axes)
    assert np.allclose(actual_matrix, expected_matrix), (
        f"{name}: expected {expected}, got {actual}"
    )


# image
image2 = sdata2.images["image"]
np.testing.assert_array_equal(image2.values, image_values)
assert list(image2.coords["c"].values) == ["r", "g", "b"]
check_transform(image2, image_transform, "image")

# labels
labels2 = sdata2.labels["labels"]
np.testing.assert_array_equal(labels2.values, labels_values)
check_transform(labels2, labels_transform, "labels")

# points
points2 = sdata2.points["points"].compute()
np.testing.assert_allclose(points2["x"].to_numpy(), points_df["x"].to_numpy())
np.testing.assert_allclose(points2["y"].to_numpy(), points_df["y"].to_numpy())
assert list(points2["gene"].astype(str)) == list(points_df["gene"].astype(str))
check_transform(sdata2.points["points"], Identity(), "points")

# shapes
shapes2 = sdata2.shapes["shapes"]
assert list(shapes2.index) == list(shapes_gdf.index)
np.testing.assert_allclose(shapes2.geometry.x, shapes_gdf.geometry.x)
np.testing.assert_allclose(shapes2.geometry.y, shapes_gdf.geometry.y)
np.testing.assert_allclose(shapes2["radius"], shapes_gdf["radius"])
check_transform(shapes2, shapes_transform, "shapes")

# table
table2 = sdata2.tables["table"]
np.testing.assert_array_equal(table2.X, table_adata.X)
assert_frame_equal(table2.obs, table.obs)
assert_frame_equal(table2.var, table.var)
attrs = table2.uns[TableModel.ATTRS_KEY]
assert attrs[TableModel.REGION_KEY] == "shapes", attrs
assert attrs[TableModel.REGION_KEY_KEY] == "region", attrs
assert attrs[TableModel.INSTANCE_KEY] == "instance_id", attrs

# The table should still point at the shapes it annotates.
annotated = sd.get_values("cell_type", sdata=sdata2, element_name="shapes", table_name="table")
assert list(annotated.index) == list(shapes_gdf.index)

print("SpatialData test passed!", flush=True)
