// Fixture: planted Semgrep p/csharp finding (insecure hash algorithm: MD5).
// Used by tests to prove the semgrep-csharp hook + CI scanner detect app-code issues.
using System;
using System.Security.Cryptography;
using System.Text;

namespace Fixtures
{
    public static class Vulnerable
    {
        // Use an explicit receiver type for rules matching MD5.ComputeHash:
        // OSS analysis need not infer the return type of the framework factory.
        public static byte[] WeakHash(string input)
        {
            using MD5 md5 = MD5.Create();
            return md5.ComputeHash(Encoding.UTF8.GetBytes(input));
        }

        // Also exercise the concrete provider constructor used by MD5 rules.
        public static byte[] WeakHashWithProvider(string input)
        {
            using MD5 md5 = new MD5CryptoServiceProvider();
            return md5.ComputeHash(Encoding.UTF8.GetBytes(input));
        }
    }
}
