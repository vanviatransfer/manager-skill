# Plan read fallbacks

Read by either brief when its `plan.py` plan read (implementer step 1; reviewer **Read at the base
SHA**) finds no Python, or its output lacks a section.

No `python3` → try `python`, then `py -3`, before the awk read.

No Python → the same read without the open owner decisions and the model-strategy record:

```
git show <base-sha>:<plan-path> | awk -v id=<id> '
  /^## /{p=/^## (Constraints|Binding decisions)/; h=/^## Phases/; q=0}
  /^### /{h=0; q=index($0,"### " id ".")==1} p||h||q'
```

No phase section printed → read from its heading (`grep -n`). No `## Constraints…` or `## Binding
decisions` section printed → `grep -n '^## '` and read them under the plan's names.
