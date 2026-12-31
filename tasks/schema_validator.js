const Ajv = require("ajv");
const addFormats = require("ajv-formats");
const glob = require("glob");
const { readFileSync } = require("fs");
const path = require("path");

process.chdir(__dirname);

const ajv = new Ajv({ allErrors: true});
addFormats(ajv);

var total = 0, failed = 0;

function validate(schemaPath, filesToValidate, validateRecord) {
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
            } else if (validateRecord) {
                try {
                    validateRecord(data, file);
                } catch (error) {
                    failed++;
                    console.error(`${file} failed validation: ${error.message}`);
                }
            }
        }
    }

}

validate("../schemas/bypassApps.json", ["../bypassApps/**/*.json"]);
validate("../schemas/bypassTweaks.json", ["../bypassTweaks/**/*.json"]);
validate("../schemas/deviceFiles.json", ["../deviceFiles/**/*.json"]);
validate("../schemas/deviceGroupFiles.json", ["../deviceGroupFiles/**/*.json"]);
// jailbreak has some .json.archive files, validating those as well
validate("../schemas/jailbreakFiles.json", ["../jailbreakFiles/**/*.json*"]);
validate("../schemas/osFiles.json", ["../osFiles/**/*.json"]);

// App identity comes from the filename; releases refer to that app folder.
const apps = new Map();
const versionKeys = new Map();
const variantIdentity = value => JSON.stringify([value.platform, value.edition ?? null]);

validate("../schemas/appFiles.json", ["../appFiles/**/*.json"], (app, file) => {
    const id = path.basename(file, ".json");
    if (path.dirname(file) !== "../appFiles" || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id) || id === "main") {
        throw new Error("Invalid app filename");
    }
    const variants = app.variants.map(variantIdentity);
    if (new Set(variants).size !== variants.length) throw new Error("Duplicate platform/edition");
    apps.set(id, app);
    versionKeys.set(id, new Set());
});

validate("../schemas/appReleaseFiles.json", ["../appReleaseFiles/**/*.json"], (version, file) => {
    const id = path.basename(path.dirname(file));
    const app = apps.get(id);
    if (path.dirname(path.dirname(file)) !== "../appReleaseFiles" || !app) throw new Error("Missing or invalid app record");
    const filename = path.basename(file);
    if (!/^[a-zA-Z0-9][a-zA-Z0-9. ()_-]*\.json$/.test(filename) || filename !== `${version.version}.json`) {
        throw new Error("Filename must match version");
    }
    if (version.app !== app.name) throw new Error("App display name mismatch");
    const variants = new Set(app.variants.map(variantIdentity));
    const releases = new Set();
    for (const release of version.releases) {
        if (!variants.has(variantIdentity(release))) throw new Error("Unknown platform/edition");
        const identity = JSON.stringify([variantIdentity(release), release.build ?? null, release.beta ?? false, release.released ?? null, release.rc ?? false, release.internal ?? false, release.legacyId ?? null, release.osMap ?? null]);
        if (releases.has(identity)) throw new Error("Duplicate release; combine its download sources");
        releases.add(identity);
    }
    const key = version.version.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/-$/, "");
    if (key === "main" || versionKeys.get(id).has(key)) throw new Error("Reserved or duplicate version key");
    versionKeys.get(id).add(key);
});

if (failed) {
    console.error(`${failed}/${total} files failed`);
    process.exit(1);
} else {
    console.log(`${total} files passed`);
    process.exit(0);
}