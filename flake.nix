{
  description = "Blink/Fugu server-sent events patch development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      devShells = forAllSystems (
        pkgs:
        let
          chromiumTools = with pkgs; [
            clang
            gn
            lld
            ninja
            pkg-config
            python3
          ];
          workspaceTools = with pkgs; [
            curl
            git
            jq
            nodejs
            ripgrep
          ];
        in
        {
          default = pkgs.mkShell {
            packages = chromiumTools ++ workspaceTools;

            shellHook = ''
              echo "blink SSE patch shell: gn, ninja, clang, python3, node, git"
            '';
          };
        }
      );
    };
}
