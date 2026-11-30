library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use IEEE.NUMERIC_STD.ALL;

entity ALU is
    generic (
        DATA_WIDTH : integer := 16
    );
    port (
        clk    : in  std_logic;
        reset  : in  std_logic;
        op     : in  std_logic_vector(2 downto 0);
        a      : in  std_logic_vector(DATA_WIDTH-1 downto 0);
        b      : in  std_logic_vector(DATA_WIDTH-1 downto 0);
        result : out std_logic_vector(DATA_WIDTH-1 downto 0)
    );
end entity ALU;

architecture Behavioral of ALU is
    signal reg_result : std_logic_vector(DATA_WIDTH-1 downto 0);
begin
    process(clk, reset)
    begin
        if reset = '1' then
            reg_result <= (others => '0');
        elsif rising_edge(clk) then
            case op is
                when "000" =>
                    reg_result <= std_logic_vector(unsigned(a) + unsigned(b));
                when "001" =>
                    reg_result <= std_logic_vector(unsigned(a) - unsigned(b));
                when others =>
                    reg_result <= (others => '0');
            end case;
        end if;
    end process;

    result <= reg_result;
end architecture Behavioral;
