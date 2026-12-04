import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const source = path.join(root, 'frontend/node_modules/swagger-ui-dist');
const target = path.join(root, 'frontend/public/docs-assets');
fs.mkdirSync(target, { recursive: true });
for (const file of ['swagger-ui-bundle.js', 'swagger-ui.css', 'LICENSE', 'NOTICE']) {
  if (fs.existsSync(path.join(source, file))) fs.copyFileSync(path.join(source, file), path.join(target, file));
}
fs.writeFileSync(path.join(target, 'init.js'), `SwaggerUIBundle({url:'/api/v1/openapi.json',dom_id:'#swagger-ui',deepLinking:false,persistAuthorization:false,requestInterceptor:async function(request){if(request.method!=='GET'){const response=await fetch('/api/v1/auth/me',{credentials:'same-origin'});const me=await response.json();request.headers['X-CSRF-Token']=me.csrf;}return request;}});`);
console.log('Bundled local Swagger UI assets with license/notice; no CDN');
