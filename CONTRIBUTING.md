# Contributing

## Report a problem

Open an issue and say what you played, which language, what you expected and what you read. The graphics card matters, too. Do not attach recordings of private calls or films.

## Change the code

1. Read [How it works](docs/DESKTOP.md) and, for the window, the [style guide](docs/STYLE-GUIDE.md).
2. Keep the change small, and add a test for new logic.
3. Run both test suites:

   ```powershell
   cargo test --locked --workspace
   .venv\Scripts\python.exe -B -X utf8 desktop\test_desktop.py
   ```

4. If it can change the words or their delay, measure before and after with `tools/bench_live.py` and write the result in [Experiments](docs/EXPERIMENTS.md), also when it failed.

## Whose code it is

Your code stays yours. By sending it you confirm that you wrote it, or may pass it on, and you allow two things: everyone may use it under the GNU GPL 3 or later, and Massimo Mazzariol may also offer it under other licenses, paid ones included. This keeps the [commercial license](NOTICE.md) possible.

## A new model

It needs a clear license and better numbers than the present one on the same sets, in at least one language. The languages that need it most are at the bottom of the [table](README.md#languages). `tools/bench_languages.py` runs the same test for all of them.
