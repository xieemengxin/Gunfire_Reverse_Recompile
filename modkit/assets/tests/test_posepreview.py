import numpy as np
import pytest

from gfassets import glb, posepreview


def test_cpu_skinning_uses_actual_bindpose_indices_and_preserves_normals():
    m = {"bones": [{"bindpose": glb.IDENTITY}], "positions": [[1, 0, 0], [0, 1, 0]], "normals": [[0, 0, 1]] * 2,
         "bone_indices": [[0, 0, 0, 0]] * 2, "bone_weights": [[1, 0, 0, 0]] * 2}
    world = glb.mat_trs([2, 3, 4], [0, 0, 0, 1], [1, 1, 1])
    p, n = posepreview.skin_mesh(m, [world])
    assert p[0] == pytest.approx([3, 3, 4])
    assert p[1] == pytest.approx([2, 4, 4])
    assert np.allclose(n, [[0, 0, 1]] * 2)


def test_weapon_is_attached_by_socket_matrix_with_material_indices_shifted():
    model = (np.array([[0., 0, 0]]), np.array([[0., 0, 1]]), np.array([[0., 0]]), [[0, 0, 0]], [0], ["body"])
    weapon = (np.array([[1., 0, 0]]), np.array([[0., 0, 1]]), np.array([[0., 0]]), [[0, 0, 0]], [0], ["weapon"])
    result = posepreview.attach_weapon(model, weapon, glb.mat_trs([2, 0, 0], [0, 0, 0, 1], [1, 1, 1]))
    assert result[0][1] == pytest.approx([3, 0, 0])
    assert result[3] == [[0, 0, 0], [1, 1, 1]] and result[4] == [0, 1]


def test_position_only_skinning_accepts_vanilla_zero_scale_effect_bones():
    mesh={'bones':[{'bindpose':glb.IDENTITY}], 'positions':[[1,2,3]], 'bone_indices':[[0,0,0,0]],'bone_weights':[[1,0,0,0]]}
    collapsed=glb.mat_trs([4,5,6],[0,0,0,1],[0,0,0])
    result=posepreview.skin_positions(mesh,[collapsed])
    assert result[0]==pytest.approx([4,5,6])
