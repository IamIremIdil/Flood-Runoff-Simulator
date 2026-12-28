**Accuracy and science**
- Validate against observed floods and calibrate the results.
- Use finer elevation data where available, and model sewers, culverts and streams.
- Use real rainfall data and storms that vary over time.
- Draw channels and barriers as lines rather than single spots.

**Security and accounts**
- Serve over HTTPS with secure cookies, and limit login and registration attempts.
- Give each user their own areas. Right now everyone shares them and can rename them.
- Add password reset, email verification, account deletion and admin roles.
- Restrict CORS, which currently allows every origin.
- Publish a privacy policy that covers KVKK.

**Reliability and scale**
- Run simulations as background jobs with progress and cancel.
- Refresh the cache when a config changes, and warn clearly when terrain is synthetic.
- Move to PostgreSQL and shared file storage for multiple users or servers.
- Pin dependency versions and add CI, logging, monitoring and backups.
- Test the login, Level 1, what-ifs and the browser interface.

**Features**
- Saved run history and side-by-side scenario comparison.
- Delete areas, search for places and support larger selections.
- Export reports, images and GIS files.
- Shareable result links.

**Usability**
- Works on phones and by keyboard.
- Turkish and English.
- A short first-run tutorial, clear error messages and legends for both levels.

**Legal and operations**
- Show data attributions.
- Check the licences before any commercial use. FABDEM is non-commercial, and the province border source needs checking.
- Check usage limits on the public map and data services.
- Host it online with a domain and a cost plan.