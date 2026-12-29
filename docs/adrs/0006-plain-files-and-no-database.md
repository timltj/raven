# Plain files, and no database

The first version had a database with files beside it, and a repair step for when the two didn't match. Claude Code reads and writes files anyway: its memory is a folder. So everything is in files, one folder for each chat, and there is one truth. To forget a chat is to delete its folder.

Each file is written whole and replaces the old one in one step, so a stop never leaves half a file.

The [traces](0017-traces-in-an-mlflow-beside-raven.md) came later, and MLflow keeps them in a database of its own. They are only a record: without them, Raven works the same.

**The price:** only one program can write, for one person. That is all Raven is for.
