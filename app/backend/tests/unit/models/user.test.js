import User from '../../../models/user.js';

describe('User email normalization', () => {
  it('lowercases only the email domain and preserves username casing', () => {
    const user = new User({
      name: 'CaseUser',
      username: 'CaseUser',
      email: 'LocalPart@EXAMPLE.COM',
    });

    expect(user.email).toBe('LocalPart@example.com');
    expect(user.username).toBe('CaseUser');
  });
});
