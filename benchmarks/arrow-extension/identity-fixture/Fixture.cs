// Fictional code for test_overlay.py: what a build leaves in an assembly.
using System.Runtime.CompilerServices;
namespace Fixture;

public static class Sample
{
    private static readonly int[] Table = [3, 1, 4, 1, 5, 9, 2, 6];

    public static string Where([CallerFilePath] string path = "") => path;

    public static string Here() => Where();

    public static int Sum(string text)
    {
        try
        {
            int sum = 0;
            foreach (int value in Table)
                sum += value * text.Length;
            return text switch { "a" => 1, "b" => 2, "c" => 3, "d" => 4, "e" => 5, "f" => 6, "g" => 7, _ => sum };
        }
        catch (System.OverflowException)
        {
            return -1;
        }
    }
}
