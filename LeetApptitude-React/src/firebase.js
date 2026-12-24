import { getApp, getApps, initializeApp } from 'firebase/app';
import {
  GoogleAuthProvider,
  createUserWithEmailAndPassword,
  getAuth,
  sendEmailVerification,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
} from 'firebase/auth';

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || 'AIzaSyAFouE1fhKqJDk90XS8sBsKjR-Ems90U-M',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || 'leetaptitude.firebaseapp.com',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || 'leetaptitude',
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || 'leetaptitude.firebasestorage.app',
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '582533895994',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '1:582533895994:web:b908a89a1a8d5982fbe203',
  measurementId: import.meta.env.VITE_FIREBASE_MEASUREMENT_ID || 'G-EBF9YLSLTT',
};

const app = getApps().length ? getApp() : initializeApp(firebaseConfig);
const auth = getAuth(app);
const googleProvider = new GoogleAuthProvider();
googleProvider.setCustomParameters({ prompt: 'select_account' });

export {
  app,
  auth,
  googleProvider,
  createUserWithEmailAndPassword,
  sendEmailVerification,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
};
