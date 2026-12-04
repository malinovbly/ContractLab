import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const lock = JSON.parse(fs.readFileSync(path.join(root, 'frontend/package-lock.json'), 'utf-8'));
const licenses = []; const notices = [];
for (const [location, info] of Object.entries(lock.packages)) {
  if (!location) continue;
  const dir = path.join(root, 'frontend', location);
  const manifest = path.join(dir, 'package.json');
  if (!fs.existsSync(manifest)) continue; // optional packages for other platforms are not installed
  const pkg = JSON.parse(fs.readFileSync(manifest, 'utf-8'));
  const licenseFiles = fs.readdirSync(dir).filter(name => /^(licen[cs]e|copying|notice)(\.|$)/i.test(name) && fs.statSync(path.join(dir, name)).isFile());
  const reviewedLicense = pkg.name === 'khroma' && info.version === '2.1.0' ? 'MIT' : undefined; // installed license reviewed 2026-12-04
  licenses.push({ name: pkg.name, version: info.version, license: info.license || pkg.license || reviewedLicense || 'UNKNOWN', scope: info.dev ? 'development' : 'runtime', integrity: info.integrity, licenseFiles: licenseFiles.map(name => location + '/' + name) });
  for (const file of licenseFiles) notices.push(`\n\n===== ${pkg.name} ${info.version} / ${file} =====\n${fs.readFileSync(path.join(dir, file), 'utf-8')}`);
}
fs.mkdirSync(path.join(root, '.local/notices'), { recursive: true });
fs.writeFileSync(path.join(root, '.local/notices/npm-notices.txt'), notices.join(''));
fs.writeFileSync(path.join(root, 'docs/evidence/npm-licenses.json'), JSON.stringify(licenses, null, 2));
fs.writeFileSync(path.join(root, 'docs/evidence/npm-sbom.json'), JSON.stringify({
  bomFormat: 'CycloneDX', specVersion: '1.6', version: 1,
  metadata: { component: { type: 'application', name: 'ContractLab UI', version: '0.1.0' } },
  components: licenses.map(item => ({ type: 'library', name: item.name, version: item.version,
    purl: `pkg:npm/${item.name}@${item.version}`,
    scope: item.scope === 'runtime' ? 'required' : 'optional',
    licenses: [{ expression: item.license }],
    properties: item.integrity ? [{ name: 'npm:integrity', value: item.integrity }] : [],
  })),
}, null, 2));
console.log(JSON.stringify({ installedNpmPackages: licenses.length, runtime: licenses.filter(x => x.scope === 'runtime').length, unknown: licenses.filter(x => x.license === 'UNKNOWN').map(x => x.name) }));
