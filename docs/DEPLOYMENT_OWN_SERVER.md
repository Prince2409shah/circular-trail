# Put CircularTrail on a server of our own (not used)

Replaced on 29 December 2026 by `docs/DEPLOYMENT.md` (ADR-030). `deploy/setup.sh`, `deploy/compose.yml` and `deploy/Caddyfile` belong to this plan.

Time: about one hour. Cost: $0, as long as you do not upgrade the Oracle account and keep to the sizes below.

**What was tested (27 December 2026, in a cloud workspace):** building the image, `setup.sh`, loading the RBI pages, HTTPS, login, logout, the limit on guessing and the live steps through Caddy. **Not tested yet:** an Oracle server, an ARM processor, a public certificate, and a real answer on the server.

```
browser --https--> Caddy --> app (login, page, API) --> PostgreSQL, Qdrant
                                  \--> Gemini (free key)
```
Only Caddy can be reached from outside. The databases have no open port.

## 1. Create the Oracle account (you)
1. Open https://www.oracle.com/cloud/free/ and press **Start for free**. Oracle asks for a phone number and a credit card to check who you are. It says that the card is not charged unless you upgrade the account.
2. Choose the **home region** carefully, for example India West (Mumbai) or India South (Hyderabad). Free servers exist only there.

## 2. Create the server
**Compute > Instances > Create instance**
- Image: **Canonical Ubuntu 24.04**.
- Shape: **Ampere, VM.Standard.A1.Flex** with **2 OCPU and 6 GB** memory. The free limit is 2 OCPU and 12 GB. Oracle may take back a server that uses less than 20% of its processor, network **and** memory for a week. With 6 GB our programs should use more than 20% of the memory.
- Network: a new virtual cloud network with a public IPv4 address.
- SSH keys: **Generate a key pair** and save the private key, for example as `C:\Users\<you>\.ssh\oracle.key`. Never share it.

If Oracle says "Out of capacity", try again later. Do not upgrade the account only for this.

## 3. Open the two web ports
**Networking > your network > Security Lists > Default Security List > Add Ingress Rules**: source `0.0.0.0/0`, protocol TCP, destination ports `80,443`. Port 22 (SSH) is open already. Open nothing else.

## 4. Copy the app and start it
In PowerShell on the laptop, with your server's IP address:

```powershell
cd C:\dev\circular-trail
uv run python deploy/pack.py
scp -i $HOME\.ssh\oracle.key data/server.tgz ubuntu@YOUR_IP:
ssh -i $HOME\.ssh\oracle.key ubuntu@YOUR_IP
```

Then on the server:

```bash
tar xzf server.tgz
bash circulartrail/deploy/setup.sh
```

The script asks for the IP address, the web address (press Enter for a free one such as `1-2-3-4.sslip.io`), the Gemini key and a password for the page. Type them only there, never into a chat. At the end it prints the address of your site.

## 5. Check it
1. Open the address in a private browser window. You must see only the login.
2. Log in and ask: "What share makes someone the beneficial owner of a company?", once with the date 1 June 2020 (25 percent) and once without (10 percent).
3. Log out. The page must be closed again.

## Later
| To do | On the server, in `circulartrail/deploy` |
|---|---|
| See if all is well | `sudo docker compose ps` |
| See what went wrong | `sudo docker compose logs app --tail 50` |
| New version | Pack, copy and unpack again, then `bash setup.sh` |
| New password | Empty the line `PASSWORD_HASH=` in `.env`, then `bash setup.sh` |
| Stop it | `sudo docker compose stop` |

- The server and the laptop share the free daily limit if they use the same key.
- Questions are written to a log on the server. Never type customer data.
- Do not add `-v` to `docker compose down`: it deletes the database, the index and the certificate.
