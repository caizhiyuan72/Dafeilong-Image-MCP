#!/usr/bin/env node
'use strict';

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const cp = require('node:child_process');

const windows = process.platform === 'win32';
const root = path.resolve(__dirname, '..');
const runtimeFiles = ['server.py', 'credentials.py', 'requirements.txt', 'bin/dafeilong-image-mcp.cjs'];
const probe = [
  'import ctypes, json, os, sys',
  'if sys.version_info < (3, 11): sys.exit(11)',
  'if os.name == "nt" and ctypes.WinDLL("shell32").IsUserAnAdmin(): sys.exit(12)',
  'print(json.dumps([sys.executable, sys.version, sys.implementation.cache_tag, sys.platform]))',
].join('\n');

class LaunchError extends Error {}

function localAbsolute(value) {
  return typeof value === 'string' && path.isAbsolute(value) &&
    (!windows || /^[A-Za-z]:[\\/]/.test(value));
}

function safePath() {
  const parts = (process.env.PATH || '').split(path.delimiter);
  return parts.filter(item => localAbsolute(item) &&
    !item.split(/[\\/]/).some(part => part.toLowerCase() === 'node_modules'));
}

function childEnvironment(directories) {
  const allowed = new Set([
    'HOME', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'SYSTEMROOT', 'WINDIR',
    'SYSTEMDRIVE', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'PROGRAMW6432',
    'TEMP', 'TMP', 'TMPDIR', 'LANG', 'LC_ALL', 'LC_CTYPE', 'USER', 'USERNAME',
    'PATHEXT', 'COMSPEC', 'HOMEDRIVE', 'HOMEPATH',
  ]);
  const env = {};
  for (const [key, value] of Object.entries(process.env)) {
    if (allowed.has(key.toUpperCase())) env[key] = value;
  }
  env.PATH = directories.join(path.delimiter);
  env.PIP_CONFIG_FILE = os.devNull;
  env.NETRC = os.devNull;
  env.PIP_DISABLE_PIP_VERSION_CHECK = '1';
  return env;
}

function regular(file) {
  try {
    const info = fs.lstatSync(file);
    return info.isFile() && !info.isSymbolicLink();
  } catch {
    return false;
  }
}

function selectPython(directories, env) {
  const names = windows ? [['py.exe', '-3'], ['python.exe']] : [['python3'], ['python']];
  for (const [name, ...prefix] of names) {
    for (const directory of directories) {
      const candidate = path.join(directory, name);
      try {
        if (!fs.statSync(candidate).isFile()) continue;
        if (!windows) fs.accessSync(candidate, fs.constants.X_OK);
      } catch {
        continue;
      }
      const check = cp.spawnSync(candidate, [...prefix, '-I', '-B', '-S', '-c', probe], {
        cwd: root, env, shell: false, windowsHide: true, timeout: 20000,
        stdio: ['ignore', 'pipe', 'ignore'], encoding: 'utf8', maxBuffer: 32768,
      });
      if (check.status === 12) {
        throw new LaunchError('Start Codex as a standard Windows user. Elevated setup is blocked.');
      }
      if (check.status !== 0 || check.error) continue;
      try {
        const info = JSON.parse(check.stdout);
        if (!Array.isArray(info) || info.length !== 4 || !localAbsolute(info[0])) continue;
        if (!fs.statSync(info[0]).isFile()) continue;
        return { executable: info[0], identity: JSON.stringify(info) };
      } catch {
        continue;
      }
    }
  }
  throw new LaunchError('Python 3.11+ with venv and pip is required on the Codex PATH.');
}

function checkDirectory(directory, privateDir) {
  const info = fs.lstatSync(directory);
  if (!info.isDirectory() || info.isSymbolicLink()) {
    throw new LaunchError('A cache directory is linked or invalid. Setup stopped.');
  }
  if (privateDir && !windows && (info.uid !== process.getuid() || (info.mode & 0o077))) {
    throw new LaunchError('The private cache must belong to this user and have mode 0700.');
  }
}

function ensureDirectory(parent, name, privateDir) {
  const directory = path.join(parent, name);
  try {
    fs.mkdirSync(directory, { mode: 0o700 });
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
  }
  checkDirectory(directory, privateDir);
  return directory;
}

function cacheFor(python) {
  const home = os.homedir();
  if (!localAbsolute(home)) throw new LaunchError('A local user home is required.');
  checkDirectory(home, false);
  const parts = windows ? ['AppData', 'Local'] :
    process.platform === 'darwin' ? ['Library', 'Caches'] : ['.cache'];
  let directory = home;
  for (const name of parts) directory = ensureDirectory(directory, name, false);
  directory = ensureDirectory(directory, 'dafeilong-image-mcp-cache', true);
  const digest = crypto.createHash('sha256');
  digest.update('dfl-venv-v1\0' + process.platform + '\0' + process.arch + '\0' + python.identity);
  for (const name of runtimeFiles) {
    const file = path.join(root, name);
    if (!regular(file)) throw new LaunchError('The public runtime package is incomplete.');
    const data = fs.readFileSync(file);
    if (name === 'requirements.txt') {
      const lines = data.toString('utf8').split(/\r?\n/).filter(Boolean);
      if (!lines.length || lines.some(line => !/^[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+$/.test(line))) {
        throw new LaunchError('Only fixed Python package versions are accepted.');
      }
    }
    digest.update('\0' + name + '\0' + data.length + '\0');
    digest.update(data);
  }
  return ensureDirectory(directory, digest.digest('hex'), true);
}

function pythonIn(directory) {
  return path.join(directory, windows ? 'Scripts' : 'bin', windows ? 'python.exe' : 'python');
}

function findReady(directory) {
  for (const name of fs.readdirSync(directory).sort()) {
    if (!/^venv-[A-Za-z0-9]{6}$/.test(name)) continue;
    const candidate = path.join(directory, name);
    try {
      checkDirectory(candidate, true);
      checkDirectory(path.join(candidate, '.ready'), true);
      checkDirectory(path.dirname(pythonIn(candidate)), false);
      if (regular(pythonIn(candidate)) && regular(path.join(candidate, 'pyvenv.cfg'))) {
        return pythonIn(candidate);
      }
    } catch {
      // An incomplete concurrent installation cannot become a runnable cache.
    }
  }
  return null;
}

function runSetup(executable, args, env, timeout, label) {
  process.stderr.write('[dafeilong-image-mcp] ' + label + '\n');
  const result = cp.spawnSync(executable, args, {
    cwd: root, env, shell: false, windowsHide: true, timeout,
    stdio: ['ignore', 'ignore', 'ignore'],
  });
  if (result.error || result.status !== 0) {
    throw new LaunchError(label + ' failed. Check Python, venv, available wheels and access to PyPI.');
  }
}

function prepare(python, env) {
  const directory = cacheFor(python);
  const ready = findReady(directory);
  if (ready) return ready;
  // Each builder owns a fresh final path. Venv scripts never need relocation.
  // Only an atomic ready-directory creation publishes a successful build.
  const target = fs.mkdtempSync(path.join(directory, 'venv-'));
  checkDirectory(target, true);
  runSetup(python.executable, ['-I', '-B', '-m', 'venv', '--copies', target], env,
    180000, 'Creating a private Python environment');
  const executable = pythonIn(target);
  checkDirectory(path.dirname(executable), false);
  if (!regular(executable) || !regular(path.join(target, 'pyvenv.cfg'))) {
    throw new LaunchError('The new Python environment is incomplete.');
  }
  runSetup(executable, [
    '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check', '--no-input',
    '--no-cache-dir', 'install', '--no-compile', '--only-binary=:all:',
    '--index-url', 'https://pypi.org/simple', '-r', path.join(root, 'requirements.txt'),
  ], env, 900000, 'Installing pinned public Python dependencies');
  runSetup(executable, ['-I', '-B', '-c', 'import httpx, mcp, openai, PIL'], env,
    60000, 'Checking installed Python dependencies');
  ensureDirectory(target, '.ready', true);
  return executable;
}

function main() {
  if (process.argv.length !== 2 || process.env.DFL_IMAGE_SOURCE !== 'ccswitch') {
    throw new LaunchError('Use the CC Switch MCP template with DFL_IMAGE_SOURCE=ccswitch.');
  }
  const directories = safePath();
  const env = childEnvironment(directories);
  const python = selectPython(directories, env);
  const executable = prepare(python, env);
  const runtime = { ...env, DFL_IMAGE_SOURCE: 'ccswitch',
    DFL_IMAGE_MODEL: process.env.DFL_IMAGE_MODEL || '',
    DFL_IMAGE_ALLOW_PAID: process.env.DFL_IMAGE_ALLOW_PAID === '1' ? '1' : '0' };
  for (const name of ['CODEX_HOME', 'DFL_IMAGE_OUTPUT_DIR']) {
    if (process.env[name] !== undefined) runtime[name] = process.env[name];
  }
  const child = cp.spawn(executable, ['-I', '-B', path.join(root, 'server.py')], {
    env: runtime, shell: false, windowsHide: true, stdio: 'inherit',
  });
  child.once('error', () => {
    process.stderr.write('[dafeilong-image-mcp] Failed to start the Python MCP.\n');
    process.exitCode = 1;
  });
  const forward = signal => {
    if (child.exitCode === null && child.signalCode === null) {
      try { child.kill(signal); } catch { process.exitCode = 1; }
    }
  };
  const interrupt = () => forward('SIGINT');
  const terminate = () => forward('SIGTERM');
  process.once('SIGINT', interrupt);
  process.once('SIGTERM', terminate);
  child.once('close', (code, signal) => {
    process.removeListener('SIGINT', interrupt);
    process.removeListener('SIGTERM', terminate);
    process.exitCode = Number.isInteger(code) ? code : (signal ? 1 : 0);
  });
}

if (require.main === module) {
  try {
    main();
  } catch (error) {
    const message = error instanceof LaunchError ? error.message :
      'Local setup failed. Check cache ownership, available disk space and runtime permissions.';
    process.stderr.write('[dafeilong-image-mcp] ' + message + '\n');
    process.exitCode = 1;
  }
}

module.exports = { main, safePath, childEnvironment, selectPython, cacheFor, prepare, findReady };
