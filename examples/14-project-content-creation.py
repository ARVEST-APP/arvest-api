import arvestapi
from utils import read_login

EMAIL, PASSWORD = read_login("examples/login/arvest-user-1.txt")
ar = arvestapi.Arvest(EMAIL, PASSWORD)

projects = ar.get_projects()

for proj in projects:
    proj.remove()

new_project = ar.create_project(title = "API Project")
print(new_project.id)

new_project.update_title("API UPDATED")
new_project.update_description("Hello world")
new_project.update_thumbnail_url("https://pinabauschzentrum.de/user/pages/files/pina-teaser-full-2.jpg")
new_project.update_workspace({
    "name": "API Project",
    "description": "Hello world",
    "authors": "Jacob Hart",
    "thumbnail_url": "https://pinabauschzentrum.de/user/pages/files/pina-teaser-full-2.jpg",
    "project_id": new_project.id,
    "workspaces": [
        {
            "workspace_mode": "presentation",
            "world_translate_x": 0,
            "world_translate_y": 0,
            "world_zoom": 1,
            "created_at": "2026-06-19T12:48:19.923Z",
            "items": [
                {
                    "uuid": "0",
                    "x": 0,
                    "y": 0,
                    "z": 0,
                    "width": 579.7742990611453,
                    "height": 534.0600971941986,
                    "rotation": 0,
                    "selected": False,
                    "item_type": "iiif_manifest",
                    "manifest_url": "https://iiif.bodleian.ox.ac.uk/iiif/manifest/e32a277e-91e2-4a6d-8ba6-cc4bad230410.json",
                    "current_canvas": 0,
                    "embed_controller": True,
                    "adapt_on_resize": True,
                    "viewport_x": -0.72265625,
                    "viewport_y": -12.557188550830148,
                    "viewport_zoom": 0.30196578076101316,
                    "lat": None,
                    "lng": None,
                    "start": None,
                    "end": None,
                    "map_zoom": 5,
                    "translate_on_init": False,
                    "current_time": 0
                }
            ],
            "edges": [],
            "annotations": [],
            "groups": []
        }
    ],
    "current_workspace": 0,
    "focus_on_init": False
})