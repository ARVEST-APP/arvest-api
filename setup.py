from setuptools import setup, find_packages

long_description = """
# arvest-api
A Python package for Arvest (https://arvest.app): your account, documents, media and projects,
the files behind documents (PeerTube videos included), IIIF annotations as Arvest writes them,
and small interfaces for notebooks (arvestapi.widgets).
"""

setup(
    name="arvestapi",
    version="0.2.1",
    description="A Python package for Arvest: documents, media, projects, and notebook widgets",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Jacob Hart",
    url="https://github.com/ARVEST-APP/arvest-api",
    install_requires=["requests"],
    extras_require={"widgets": ["ipywidgets>=7"], "media": ["pillow", "opencv-python"]},
    python_requires=">=3.9",
    packages=find_packages(exclude=("tests", "examples", "new-examples", "scripts")),
)
