# Portrait asset

`portrait-base.obj` is the head and eyeball topology extracted from the
[MakeHuman Community base mesh](https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/makehuman/data/3dobjs/base.obj).
The upstream [asset license](https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/LICENSE.md)
dedicates the base mesh under [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
No external statue, proprietary model, or image is bundled.

Reproduce the cropped, triangulated asset from the linked source OBJ with
`python3 tools/make_portrait.py base.obj assets/portrait-base.obj`. The app
reshapes the neutral model and computes smooth normals before placing it on the
original Ocean Notes monument.
