{
  description = "Star Federation Blink/SSE native patch workspace";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    depot-tools = {
      url = "git+https://chromium.googlesource.com/chromium/tools/depot_tools.git?rev=5155865cca5e79641f6f1c731279a428e2aa1b63";
      flake = false;
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      depot-tools,
    }:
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
            bison
            clang
            curl
            file
            flex
            gn
            gperf
            jq
            lld
            ninja
            patch
            perl
            pkg-config
            python3
            ripgrep
            unzip
            which
            xz
            zip
          ];
          workspaceTools = with pkgs; [
            git
            nodejs
          ];
        in
        {
          default = pkgs.mkShell {
            packages = chromiumTools ++ workspaceTools;

            shellHook = ''
              export DEPOT_TOOLS_UPDATE=0
              export DEPOT_TOOLS_WIN_TOOLCHAIN=0
              export DEPOT_TOOLS_DIR="/data/blink/depot_tools"
              if [ ! -d "$DEPOT_TOOLS_DIR" ]; then
                mkdir -p /data/blink
                cp -a "${depot-tools}" "$DEPOT_TOOLS_DIR"
                chmod -R u+w "$DEPOT_TOOLS_DIR"
              fi
              export PATH="$PWD/scripts:$DEPOT_TOOLS_DIR:$PATH"
              export CHROMIUM_REVISION_FILE="$PWD/chromium_revision.txt"
              export CHROMIUM_DIR="/data/blink/chromium"
              echo "blink workspace: chromium $(cat "$CHROMIUM_REVISION_FILE")"
            '';
          };
        }
      );
    };
}
