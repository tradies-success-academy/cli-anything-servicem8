import os

from setuptools import find_namespace_packages, setup

_here = os.path.abspath(os.path.dirname(__file__))
with open(os.path.join(_here, "README.md"), encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="cli-anything-servicem8",
    version="0.1.0",
    description="CLI-Anything harness for the ServiceM8 REST API: jobs, customers, quotes, notes, tasks and bookings",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Tradies Success Academy",
    license="Apache-2.0",
    url="https://github.com/tradies-success-academy/cli-anything-servicem8",
    python_requires=">=3.9",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    package_data={"cli_anything.servicem8": ["skills/SKILL.md", "README.md"]},
    install_requires=["click>=8.0,<9"],
    extras_require={"dev": ["pytest>=7.0"]},
    entry_points={
        "console_scripts": [
            "cli-anything-servicem8=cli_anything.servicem8.servicem8_cli:main",
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: Apache Software License",
        "Operating System :: OS Independent",
    ],
)
