const Ajv = require("ajv");
const addFormats = require("ajv-formats");
const glob = require("glob");
const { readFileSync } = require("fs");
const path = require("path");



const ajv = new Ajv({ allErrors: true});
addFormats(ajv);

var total = 0, failed = 0;

function validate(schemaPath, filesToValidate) {
    const schema = JSON.parse(readFileSync(schemaPath))
    const validator = ajv.compile(schema);

    for (const pattern of filesToValidate) {
        const files = glob.sync(pattern);
        for (const file of files) {
            total++;

            const data = JSON.parse(readFileSync(file));
            const valid = validator(data);
            if (!valid) {
                failed++;
                console.error(`${file} failed validation`);
                console.error(validator.errors);
            }
        }
    }

}

function appApiRecord(filename, app) {
    const basename = path.basename(filename);
    if (!basename.endsWith('.json')) throw new Error('Source record must be a JSON file');
    const key = basename.slice(0, -5);
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(key) || key === 'main') {
        throw new Error(`Invalid source filename: ${basename}`);
    }
    if (Object.hasOwn(app, 'key')) throw new Error('Source record must not contain key');
    return { ...app };
}

function appReleaseApiRecord(filename, version, appRecord) {
    const basename = path.basename(filename);
    const app = path.basename(path.dirname(filename));
    if (!/^[a-zA-Z0-9][a-zA-Z0-9. ()_-]*\.json$/.test(basename) ||
        basename !== `${version.version}.json`) throw new Error('Filename must match version');
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(app) || app === 'main') throw new Error('Invalid app folder');
    if (Object.hasOwn(version, 'key')) throw new Error('Source must not contain key');
    if (!appRecord || version.app !== appRecord.name) throw new Error('App display name mismatch');
    const identity = value => JSON.stringify([value.platform, value.edition ?? null]);
    const variants = appRecord.variants.map(identity);
    if (new Set(variants).size !== variants.length) throw new Error('Duplicate app platform/edition');
    const seen = new Set();
    for (const release of version.releases) {
        if (!variants.includes(identity(release))) throw new Error('Unknown platform/edition');
        const id = JSON.stringify([identity(release), release.build ?? null, release.beta ?? false, release.released ?? null, release.rc ?? false, release.internal ?? false, release.legacyId ?? null, release.osMap ?? null]);
        if (seen.has(id)) throw new Error('Duplicate release; combine its download sources');
        seen.add(id);
    }
    const key = basename.slice(0, -5).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/-$/, '');
    if (key === 'main') throw new Error('Reserved version key');
    return { app: version.app, key, version: version.version,
        releases: version.releases.map(release => ({ ...release, beta: release.beta ?? false })) };
}

function loadAppCatalog(root = path.resolve(__dirname, '..')) {
    const read = file => JSON.parse(readFileSync(file, 'utf8'));
    const appValidator = ajv.compile(read(path.join(__dirname, '../schemas/appFiles.json')));
    const releaseValidator = ajv.compile(read(path.join(__dirname, '../schemas/appReleaseFiles.json')));
    const apps = Object.create(null), versions = Object.create(null);
    let count = 0;
    const check = (validator, data, file) => {
        if (!validator(data)) throw new Error(`${file}: ${ajv.errorsText(validator.errors)}`);
    };
    for (const file of glob.sync('appFiles/**/*.json', {cwd: root}).sort()) {
        if (file.split('/').length !== 2) throw new Error(`Invalid app path: ${file}`);
        const data = read(path.join(root, file));
        check(appValidator, data, file);
        const id = path.basename(file, '.json');
        const identities = data.variants.map(v => JSON.stringify([v.platform, v.edition ?? null]));
        if (new Set(identities).size !== identities.length) throw new Error(`Duplicate platform/edition: ${file}`);
        apps[id] = appApiRecord(file, data);
        versions[id] = [];
        count++;
    }
    for (const file of glob.sync('appReleaseFiles/**/*.json', {cwd: root}).sort()) {
        if (file.split('/').length !== 3) throw new Error(`Invalid version path: ${file}`);
        const data = read(path.join(root, file));
        check(releaseValidator, data, file);
        const id = path.basename(path.dirname(file));
        const exported = appReleaseApiRecord(file, data, apps[id]);
        if (versions[id].some(v => v.key === exported.key)) throw new Error(`Version key collision: ${file}`);
        versions[id].push(exported);
        count++;
    }
    return { apps, versions, count };
}

module.exports = { loadAppCatalog };

if (require.main === module) {
    process.chdir(__dirname);
    validate("../schemas/bypassApps.json", ["../bypassApps/**/*.json"]);
    validate("../schemas/bypassTweaks.json", ["../bypassTweaks/**/*.json"]);
    validate("../schemas/deviceFiles.json", ["../deviceFiles/**/*.json"]);
    validate("../schemas/deviceGroupFiles.json", ["../deviceGroupFiles/**/*.json"]);
    // jailbreak has some .json.archive files, validating those as well
    validate("../schemas/jailbreakFiles.json", ["../jailbreakFiles/**/*.json*"]);
    validate("../schemas/osFiles.json", ["../osFiles/**/*.json"]);

    try {
        total += loadAppCatalog().count;
    } catch (error) {
        failed++;
        total++;
        console.error(error.message);
    }

    if (failed) {
        console.error(`${failed}/${total} files failed`);
        process.exit(1);
    } else {
        console.log(`${total} files passed`);
        process.exit(0);
    }
}
