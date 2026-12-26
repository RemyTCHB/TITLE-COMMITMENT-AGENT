import { initializeApp } from 'firebase/app';
import { GoogleAuthProvider, connectAuthEmulator, getAuth, signInWithCredential, signInWithCustomToken, signInWithPopup, signOut } from 'firebase/auth';
import { connectFirestoreEmulator, getFirestore } from 'firebase/firestore';
import { connectStorageEmulator, getStorage } from 'firebase/storage';
import { EMULATORS, TEAM_DOMAIN, firebaseConfig } from './config.js';

export const app = initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const db = getFirestore(app);
export const storage = getStorage(app);

if (EMULATORS) {
  connectAuthEmulator(auth, 'http://127.0.0.1:9099', { disableWarnings: true });
  connectFirestoreEmulator(db, '127.0.0.1', 8085);
  connectStorageEmulator(storage, '127.0.0.1', 9199);
  // Tests only: the Auth emulator accepts a made-up Google account without the popup. Never in the real build.
  window.__emulatorSignIn = (email, verified = true) => signInWithCredential(auth, GoogleAuthProvider.credential(
    JSON.stringify({ sub: 'emu-' + email, email, email_verified: verified, name: email.split('@')[0] })));
}

// A verified Google account. Whether it may use the app is the engine's call (/v1/me): @totalchb.com, or a guest the
// owner let in from the hub's team (owner 2026-12-26). The database rules check the same.
export function teamAccount(user) {
  return !!user && user.emailVerified;
}

export const companyAccount = user => (user?.email || '').toLowerCase().endsWith('@' + TEAM_DOMAIN);

export async function signIn() {
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });  // every Google account: guests sign in with theirs
  const { user } = await signInWithPopup(auth, provider);
  if (!teamAccount(user)) {
    await signOut(auth);
    throw new Error(`${user.email} isn't a verified Google account.`);
  }
  return user;
}

export const signOutNow = () => signOut(auth);

// Login As User: the engine's one-time sign-in for someone else (or back to the owner).
export const signInWithToken = token => signInWithCustomToken(auth, token);
