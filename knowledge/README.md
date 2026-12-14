# Knowledge

`knowledge.md` in this folder is the knowledge half of the model’s system prompt. Do not edit it here. It is made from the public tables in the [data repository](https://github.com/jdzhrch/local-news-source-data), together with the page’s data file `static/data/guide-data.json`, by a build step outside this repository. `scripts/copy_guide.py` copies both files into this repository, so the model matches against the same content the page shows. The server refuses to start without it.
