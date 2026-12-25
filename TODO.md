# Future work

Items raised while working on this repository and not done yet.

## Compressed pickle functions

- Remove or regenerate the data files that fail `xz --test`. About 6 were
  found, all cut short when they were written. This is a one-time cleanup
  and not a job for `save_obj` or `load_obj`.
- Write a small audit script: run `xz --test` over a directory, list the
  files that fail, and list leftover `.tmp` files from runs that were
  killed.
- At the call sites, skip and record a damaged file instead of stopping
  the whole run.
- Set `DEFAULT_SAVE_DIR` and `DEFAULT_LOAD_DIR` to the real defaults.
  Both are `"."` as placeholders.
- Compare the standard `lzma` module with the `xz` command. It needs no
  external command and writes the same file format, but it is
  single-threaded: writing was about four times slower in a 1 GB test.
- Compare zstd with xz. It is much faster at a similar compression
  ratio, but existing files would need converting or a format check on
  load.
- Add file locking if two jobs can ever save the same file at the same
  time. Today they cannot.
- Consider storage other than files, such as an object store or a
  database.

## Calendar widget

- The app did not like "the doc string" when the calendar was first
  tried in it. Find out what it was and fix it. Two likely causes are
  already handled in `date_calendar.py`: a `doc_link` that is not a
  string is left out with a warning, and the example in the module
  docstring is marked as code.

## Page documentation

- Weekly alerts tab: say which week or weeks the "anomalies per week"
  donut charts cover.
- Data monitor tab: describe the display beyond "by number of files
  ingested and by VAR_ST".
- Search page: replace the "for now" results section when the results
  are settled.
- Add the remaining figures as the images become available.
- Add a Sphinx `conf.py` if this repository should build the pages
  itself.
