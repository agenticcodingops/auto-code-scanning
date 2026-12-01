// Fixture: DES for the p/csharp registry pack; MD5 for the offline hook rules.
// Used by tests to prove the semgrep-csharp hook + CI scanner detect app-code issues.
using System;
using System.Security.Cryptography;
using System.Text;

namespace Fixtures
{
    public static class Vulnerable
    {
        // Matches csharp.dotnet.security.use_deprecated_cipher_algorithm.use_deprecated_cipher_algorithm.
        public static void WeakCipher()
        {
            DES.Create();
        }

        // Declare the receiver outside using: the scanner must see an ordinary
        // typed local declaration rather than infer its type from using syntax.
        public static byte[] WeakHash(string input)
        {
            MD5 md5 = MD5.Create();
            using (md5)
            {
                return md5.ComputeHash(Encoding.UTF8.GetBytes(input));
            }
        }

        // Also exercise the concrete provider constructor used by MD5 rules.
        public static byte[] WeakHashWithProvider(string input)
        {
            // Keep the concrete receiver type so matching does not depend on
            // inferring the framework provider's inheritance from MD5.
            MD5CryptoServiceProvider md5 = new MD5CryptoServiceProvider();
            using (md5)
            {
                return md5.ComputeHash(Encoding.UTF8.GetBytes(input));
            }
        }
    }
}
