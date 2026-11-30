import copy
import json
from pathlib import Path

import pytest
from gfmod_sdk import handrig, features

DATA = Path(__file__).resolve().parents[2] / 'assets/tests/data/hand_pose_vectors.json'


def data():
    return json.loads(DATA.read_text(encoding='utf-8'))


def test_shared_profile_is_valid_and_rejects_shared_malformed_cases():
    d = data();handrig.validate(d['profile'])
    for bad in d['invalid']:
        profile = copy.deepcopy(d['profile']);node = profile
        for part in bad['path'][:-1]:
            node = node[part]
        node[bad['path'][-1]] = bad['value']
        with pytest.raises(handrig.RigError):
            handrig.validate(profile)


def test_feature_requires_new_loader_and_all_nested_fields_are_registered():
    resource = {'prefab':'own_rig','profile':data()['profile']}
    assert handrig.resource(resource) is resource
    client = {'heroes':[{'model':{'bundles':[{'hand_rig':resource}]}}]}
    assert features.unknown(client) == []
    version, reasons, unknown = features.required({}, client)
    assert version == '0.5.0'
