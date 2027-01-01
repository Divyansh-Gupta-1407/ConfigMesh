# Demonstration

One command shows the complete platform in 15 steps, in about a minute. It uses the real backend, database and C++ SDK, and checks every step: if something is wrong, it stops with an error.

## Run it

Start ConfigMesh and create an administrator account as described in the [README](../README.md#quick-start-with-docker). Then:

```bash
docker compose build demo
docker compose run --rm demo             # or, to explain each step: demo python run_demo.py --pause
```

It asks for your login. With `--pause`, it waits for Enter after each step. You can repeat it: every run creates a new organization, and nothing else is changed. The demo runs its own copies of the services inside its container, so it does not disturb others.

Keep the dashboard at <http://127.0.0.1:8081> open beside it. The new organization shows each change, the history and the connected SDKs.

## The steps

| | Step | What it shows |
|---|---|---|
| 1 | Create an organization | Each customer is separate |
| 2 | Create Development, Staging and Production | The same flag can differ in each |
| 3 | Create the flag `new_payment_gateway` | New flags are disabled everywhere |
| 4 | Start the Order Service with the C++ SDK, twice | Applications need only an address and an API key |
| 5 | Switch it on for 0% | Ready, but nobody is affected |
| 6 | Increase to 5% | A careful start |
| 7 | Order again | The same users are chosen every time |
| 8 | Increase to 20% | Users chosen before stay chosen |
| 9 | Compare both instances | The change arrived everywhere without a restart, and they agree |
| 10 | Cut the connection to ConfigMesh, and stop one instance | An outage |
| 11 | Keep ordering | The last configuration stays in use, also after a restart |
| 12 | Restore the connection | The change made meanwhile arrives by itself |
| 13 | Let the new gateway fail | Only users of the new gateway are affected |
| 14 | Roll back to 0% | Orders work again, without deploying anything |
| 15 | Show the history and audit log | Every version and every action is recorded |

**About the percentages:** with 100 users, 5% selects 2 and 20% selects 10. That is chance, as with any small group; for 10,000 users the same flag selects 20.0%.

**About the outage:** the demo interrupts the connection between the services and ConfigMesh rather than stopping ConfigMesh, so your platform keeps running. To see a real one, start the [demo services](deployment/local.md#add-the-demo-services), run `docker compose stop backend`, place orders, and start it again.

Without Docker, see the [demo README](../demo/README.md#demonstration).
