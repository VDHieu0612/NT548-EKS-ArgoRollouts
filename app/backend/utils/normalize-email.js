export default function normalizeEmail(email) {
  if (typeof email !== 'string') return email;

  const trimmedEmail = email.trim();
  const separator = trimmedEmail.lastIndexOf('@');

  if (separator === -1) return trimmedEmail;

  const localPart = trimmedEmail.slice(0, separator);
  const domain = trimmedEmail.slice(separator + 1).toLowerCase();
  return `${localPart}@${domain}`;
}
