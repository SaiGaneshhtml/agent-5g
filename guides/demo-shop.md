# Demo shop

Notes that the developers of the demo shop keep about it.

## How the parts fit together

The website sends everything under `/api` to the API. The API opens a new database connection for each request. So when the database is down, the API answers 503, and when the website is down, nobody can reach the API.

## SIGN_IN_SECRET

The API signs people in with this setting. It must have at least 32 characters. If it is shorter, the API writes "SIGN_IN_SECRET must be at least 32 characters" and closes by itself, again and again. A restart does not help. Set a longer value in the environment settings of the api service and create the container again.

## DB_HOST

The name of the database container, normally `db`. If it is wrong, the API runs but answers 503, and its log says that the host name cannot be resolved. The database itself is healthy. Remove the DB_HOST setting to get the normal value back, then create the api container again.

## BUG

A switch that breaks the price calculation on purpose, so that every request ends with ZeroDivisionError and answer 500. Remove the BUG setting and create the api container again. It is for demos only and must be empty in normal use.

## Backups

The demo shop has no backups, because its data is not real. Creating the database container again gives an empty shop.
