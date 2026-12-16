import open3d as o3d

# Create a sample wall
wall = o3d.geometry.TriangleMesh.create_box(
    width=6.0,
    height=0.15,
    depth=3.0
)

# Add surface shading and color
wall.compute_vertex_normals()
wall.paint_uniform_color([0.2, 0.7, 0.9])

# Calculate dimensions
bbox = wall.get_axis_aligned_bounding_box()
dimensions = bbox.get_extent()

print("Wall dimensions:", dimensions)

# Open an interactive 3D viewer
o3d.visualization.draw_geometries(
    [wall],
    window_name="SCANDALO - Open3D Test",
    width=1000,
    height=700
)
