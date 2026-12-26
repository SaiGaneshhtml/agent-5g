# Docker

## Exit codes

- 0: a normal stop. A person, a tool or the program itself ended it.
- 1: the program stopped because of its own error. The last log lines usually say why.
- 125, 126, 127: the container could not start its program. The command or the image is wrong.
- 137: the program was killed. If "out of memory" is true, it used too much memory. If not, a person or a tool killed it, or it did not stop in time.
- 139: the program crashed while using memory in a wrong way.
- 143: it was asked to stop and did so.

## Out of memory

The container used more memory than its limit, so the system killed it with exit code 137. A restart helps only for a while. Look for a memory leak or a very large request, or raise the memory limit in the Compose file.

## A paused container

A paused container is frozen. It keeps its memory but answers nothing, so requests wait until they time out. Its logs show no error. Waking it up is enough.

## A container that keeps restarting

The program ends right after it starts, and the restart rule starts it again. Restarting it by hand does not help. The cause is nearly always a wrong setting, a missing file or another service that is not ready.

## Address already in use

Another program on the computer uses the same port. The container cannot start until that program is closed or the port in the Compose file is changed.

## Host name cannot be resolved

Inside Docker Compose, a service is reached by its service name. This error means that the name is wrong, that the service is not in the same network, or that its container does not exist.
