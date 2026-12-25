"""Delete one person's data: ``python -m job_board.deletion --person <number or sign-in id>``."""

from job_board.deletion.command import main

raise SystemExit(main())
